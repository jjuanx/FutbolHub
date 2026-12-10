import logging
import uuid

from flask import (
    abort,
    flash,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from flask_login import current_user, login_required

from app.features.dataset import dataset_bp, versioning
from app.features.dataset.export import DatasetExportError, build_json_export, dumps_json_export
from app.features.dataset.forms import DataSetForm, EditDataSetForm, FootballDataSetForm, NewVersionForm
from app.features.dataset.models import FootballDataSet
from app.features.dataset.services import (
    DataSetService,
    DOIMappingService,
    DSDownloadRecordService,
    DSMetaDataService,
    DSViewRecordService,
)

logger = logging.getLogger(__name__)


dataset_service = DataSetService()
dsmetadata_service = DSMetaDataService()
doi_mapping_service = DOIMappingService()
ds_view_record_service = DSViewRecordService()


@dataset_bp.route("/dataset/upload", methods=["GET"])
@login_required
def create_dataset():
    return render_template("dataset/upload_dataset.html", form=DataSetForm())


@dataset_bp.route("/dataset/upload", methods=["POST"])
@login_required
def upload_dataset():
    if request.form.get("dataset_type") == "football":
        form = FootballDataSetForm()
        if not form.validate_on_submit():
            return jsonify({"message": form.errors}), 400

        result = dataset_service.upload_football_dataset(form=form, current_user=current_user)
        _flash_if_partial(result)
        payload = {"message": result["message"]}
        if "errors" in result:
            payload["errors"] = result["errors"]
        return jsonify(payload), result["code"]

    form = DataSetForm()
    if not form.validate_on_submit():
        return jsonify({"message": form.errors}), 400

    result = dataset_service.upload_dataset(form=form, current_user=current_user)
    _flash_if_partial(result)
    return jsonify({"message": result["message"]}), result["code"]


def _flash_if_partial(result: dict) -> None:
    """A "partial" upload answers 200, so the page goes on to the list: tell the user there (#61)."""
    if result.get("status") == "partial":
        flash(f"{result['message']}. It is listed under your unsynchronized datasets.", "warning")


@dataset_bp.route("/dataset/list", methods=["GET", "POST"])
@login_required
def list_dataset():
    return render_template(
        "dataset/list_datasets.html",
        datasets=dataset_service.get_synchronized(current_user.id),
        local_datasets=dataset_service.get_unsynchronized(current_user.id),
    )


@dataset_bp.route("/dataset/<int:dataset_id>/new-version", methods=["GET", "POST"])
@login_required
def new_version(dataset_id):
    """Publish a new major version of a football dataset with other CSV files (#35)."""
    dataset = dataset_service.get_or_404(dataset_id)
    if dataset.user_id != current_user.id:
        abort(403)
    form = NewVersionForm()
    try:
        versioning.check_can_publish_new_version(dataset, current_user)
    except versioning.NewVersionError as exc:
        return render_template("dataset/new_version.html", dataset=dataset, form=None, error=exc.message), exc.code

    if request.method == "POST":
        if not form.validate_on_submit():
            return render_template("dataset/new_version.html", dataset=dataset, form=form, error="Invalid form"), 400
        uploads = [
            (file.filename, file.read(versioning.MAX_VERSION_CSV_SIZE + 1))
            for file in request.files.getlist("files")
            if file and file.filename
        ]
        try:
            new_dataset = versioning.publish_new_version(dataset, uploads, request.form.getlist("remove"), current_user)
        except versioning.NewVersionError as exc:
            page = render_template(
                "dataset/new_version.html", dataset=dataset, form=form, error=exc.message, errors=exc.errors
            )
            return page, exc.code
        flash(f"Version {new_dataset.get_version()} published with a new DOI.", "success")
        return redirect(url_for("dataset.subdomain_index", doi=new_dataset.ds_meta_data.dataset_doi))

    return render_template("dataset/new_version.html", dataset=dataset, form=form)


@dataset_bp.route("/dataset/<int:dataset_id>/edit", methods=["GET", "POST"])
@login_required
def edit_dataset(dataset_id):
    dataset = dataset_service.get_any_dataset(dataset_id)
    if not dataset:
        abort(404)
    if dataset.user_id != current_user.id:
        abort(403)

    form = EditDataSetForm() if request.method == "POST" else EditDataSetForm.from_dataset(dataset)
    if request.method == "POST" and form.validate_on_submit():
        result = dataset_service.update_metadata(dataset, form.get_changes(), current_user)
        if result["code"] == 200:
            flash("Dataset metadata updated.", "success")
            return redirect(url_for("dataset.list_dataset"))
        form.title.errors.append(result["message"])
        # The status of the service: 400 for invalid values, 502 when the deposition cannot be updated.
        return render_template("dataset/edit_dataset.html", form=form, dataset=dataset), result["code"]
    status = 400 if request.method == "POST" else 200
    return render_template("dataset/edit_dataset.html", form=form, dataset=dataset), status


@dataset_bp.route("/dataset/file/upload", methods=["POST"])
@login_required
def upload():
    file = request.files.get("file")
    filename = ((file.filename or "") if file else "").lower()
    if filename.endswith(".csv"):
        result = dataset_service.save_temp_csv(file, current_user)
    elif filename.endswith(".zip"):
        result = dataset_service.save_temp_zip(file, current_user)
    else:
        result = dataset_service.save_temp_uvl(file, current_user)
    payload = {"message": result["message"]}
    for key in ("filename", "filenames", "skipped", "errors", "report"):
        if key in result:
            payload[key] = result[key]
    return jsonify(payload), result["code"]


@dataset_bp.route("/dataset/file/github", methods=["POST"])
@login_required
def import_github():
    data = request.get_json(silent=True) or {}
    result = dataset_service.import_github_repository(
        data.get("url"), data.get("branch"), data.get("folder"), current_user
    )
    payload = {"message": result["message"]}
    for key in ("filenames", "errors", "report"):
        if key in result:
            payload[key] = result[key]
    return jsonify(payload), result["code"]


@dataset_bp.route("/dataset/file/delete", methods=["POST"])
@login_required
def delete():
    filename = (request.get_json() or {}).get("file")
    result = dataset_service.delete_temp_file(filename, current_user)
    payload = {k: result[k] for k in ("message", "error") if k in result}
    return jsonify(payload), result["code"]


def _record_download(dataset_id, resp, cookie):
    """Set the download cookie on the response and record the download once per browser."""
    if not request.cookies.get("download_cookie"):
        # Two years, matching hubfile: a session cookie made the download
        # dedupe reset whenever the browser closed.
        resp.set_cookie("download_cookie", cookie, max_age=60 * 60 * 24 * 365 * 2)
    DSDownloadRecordService().record_download(current_user, dataset_id, cookie)
    return resp


@dataset_bp.route("/dataset/download/<int:dataset_id>", methods=["GET"])
def download_dataset(dataset_id):
    """ZIP with the dataset's files; a football dataset downloads its original CSV files (#22)."""
    dataset = dataset_service.get_or_404(dataset_id)
    tmp_dir, zip_name = dataset_service.build_download_archive(dataset)

    cookie = request.cookies.get("download_cookie") or str(uuid.uuid4())
    resp = make_response(send_from_directory(tmp_dir, zip_name, as_attachment=True, mimetype="application/zip"))
    return _record_download(dataset_id, resp, cookie)


@dataset_bp.route("/dataset/download/<int:dataset_id>/json", methods=["GET"])
def download_dataset_json(dataset_id):
    """JSON export of a football dataset: metadata, matches and standings (#22).

    Public like the ZIP download, and it counts as a download of the dataset too.
    """
    dataset = dataset_service.get_or_404(dataset_id)
    if not isinstance(dataset, FootballDataSet):
        abort(404)
    try:
        document = build_json_export(dataset)
    except DatasetExportError as error:
        logger.warning("JSON export of dataset %s failed: %s", dataset_id, error)
        return jsonify({"message": "Los ficheros CSV del dataset no son válidos, no se puede exportar."}), 422

    cookie = request.cookies.get("download_cookie") or str(uuid.uuid4())
    resp = make_response(dumps_json_export(document))
    resp.mimetype = "application/json"
    resp.headers["Content-Disposition"] = f"attachment; filename=dataset_{dataset_id}.json"
    return _record_download(dataset_id, resp, cookie)


@dataset_bp.route("/doi/<path:doi>/", methods=["GET"])
def subdomain_index(doi):

    # Check if the DOI is an old DOI
    new_doi = doi_mapping_service.get_new_doi(doi)
    if new_doi:
        # Redirect to the same path with the new DOI
        return redirect(url_for("dataset.subdomain_index", doi=new_doi), code=302)

    # Try to search the dataset by the provided DOI (which should already be the new one). The DOI of
    # each version opens that version, also once there are newer ones (#36).
    ds_meta_data = dsmetadata_service.filter_by_doi(doi)

    if not ds_meta_data:
        # The concept DOI stands for every version: it opens the latest one, as in Zenodo (#36).
        latest = dsmetadata_service.latest_by_concept_doi(doi)
        if latest:
            return redirect(url_for("dataset.subdomain_index", doi=latest.dataset_doi), code=302)
        abort(404)

    # Get dataset
    dataset = ds_meta_data.data_set

    # Save the cookie to the user's browser
    user_cookie = ds_view_record_service.create_cookie(dataset=dataset)
    resp = make_response(_render_dataset(dataset))
    resp.set_cookie("view_cookie", user_cookie, max_age=60 * 60 * 24 * 365 * 2)

    return resp


@dataset_bp.route("/dataset/unsynchronized/<int:dataset_id>/", methods=["GET"])
@login_required
def get_unsynchronized_dataset(dataset_id):

    # Get dataset
    dataset = dataset_service.get_unsynchronized_dataset(current_user.id, dataset_id)

    if not dataset:
        abort(404)

    return _render_dataset(dataset)


def _render_dataset(dataset):
    """The dataset page (#20): the common blocks, and the football block for a football dataset."""
    football = dataset_service.football_view(dataset) if dataset.dataset_type == "football" else None
    return render_template("dataset/view_dataset.html", dataset=dataset, football=football)
