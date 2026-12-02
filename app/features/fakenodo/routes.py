"""Simulate the HTTP calls made by ZenodoService, without external requests."""

from io import BytesIO

from flask import jsonify, request, send_file, url_for
from werkzeug.exceptions import BadRequest
from werkzeug.utils import secure_filename

from app.features.fakenodo import fakenodo_bp
from app.features.fakenodo.services import DepositionStore

store = DepositionStore()
BASE = "/api/deposit/depositions"


@fakenodo_bp.errorhandler(400)
@fakenodo_bp.errorhandler(404)
@fakenodo_bp.errorhandler(409)
@fakenodo_bp.errorhandler(413)
def api_error(error):
    return jsonify(status=error.code, message=error.description), error.code


def file_response(deposition_id, file):
    file["links"] = {
        "download": url_for("fakenodo.download_file", deposition_id=deposition_id, file_id=file["id"], _external=True)
    }
    return file


def deposition_response(deposition):
    deposition_id = deposition["id"]
    deposition["links"] = {
        "self": url_for("fakenodo.get_deposition", deposition_id=deposition_id, _external=True),
        "publish": url_for("fakenodo.publish_deposition", deposition_id=deposition_id, _external=True),
        "edit": url_for("fakenodo.edit_deposition", deposition_id=deposition_id, _external=True),
        "discard": url_for("fakenodo.discard_metadata", deposition_id=deposition_id, _external=True),
        "newversion": url_for("fakenodo.new_version", deposition_id=deposition_id, _external=True),
        "latest_draft": url_for(
            "fakenodo.get_deposition", deposition_id=deposition.pop("latest_draft_id"), _external=True
        ),
    }
    deposition["files"] = [file_response(deposition_id, file) for file in deposition["files"]]
    return deposition


@fakenodo_bp.get("/health")
def health():
    return {"service": "fakenodo", "status": "ok"}, 200


@fakenodo_bp.route(BASE, methods=["GET", "POST"], strict_slashes=False)
def depositions():
    if request.method == "GET":
        return jsonify([deposition_response(deposition) for deposition in store.list()])
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("metadata", {}), dict):
        raise BadRequest("Expected a JSON object with an optional metadata object")
    return jsonify(deposition_response(store.create(data.get("metadata", {})))), 201


@fakenodo_bp.get(BASE + "/<int:deposition_id>")
def get_deposition(deposition_id):
    return jsonify(deposition_response(store.get(deposition_id)))


@fakenodo_bp.post(BASE + "/<int:deposition_id>/files")
def upload_file(deposition_id):
    request.max_content_length = 16 * 1024 * 1024
    file = request.files.get("file")
    if file is None:
        raise BadRequest("A multipart file field named 'file' is required")
    filename = secure_filename(request.form.get("name") or file.filename or "")
    if not filename:
        raise BadRequest("A non-empty file name is required")
    return jsonify(file_response(deposition_id, store.upload(deposition_id, filename, file.read()))), 201


@fakenodo_bp.get(BASE + "/<int:deposition_id>/files/<int:file_id>")
def download_file(deposition_id, file_id):
    filename, content = store.download(deposition_id, file_id)
    return send_file(BytesIO(content), download_name=filename, as_attachment=True, mimetype="application/octet-stream")


@fakenodo_bp.post(BASE + "/<int:deposition_id>/actions/publish")
def publish_deposition(deposition_id):
    return jsonify(deposition_response(store.publish(deposition_id))), 202


@fakenodo_bp.delete(BASE + "/<int:deposition_id>")
def delete_deposition(deposition_id):
    store.delete(deposition_id)
    return "", 204


@fakenodo_bp.put(BASE + "/<int:deposition_id>")
def update_metadata(deposition_id):
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("metadata"), dict):
        raise BadRequest("Expected a JSON object containing a metadata object")
    return jsonify(deposition_response(store.update_metadata(deposition_id, data["metadata"])))


@fakenodo_bp.post(BASE + "/<int:deposition_id>/actions/edit")
def edit_deposition(deposition_id):
    return jsonify(deposition_response(store.edit(deposition_id))), 201


@fakenodo_bp.post(BASE + "/<int:deposition_id>/actions/discard")
def discard_metadata(deposition_id):
    return jsonify(deposition_response(store.discard(deposition_id))), 201


@fakenodo_bp.post(BASE + "/<int:deposition_id>/actions/newversion")
def new_version(deposition_id):
    return jsonify(deposition_response(store.new_version(deposition_id))), 201


@fakenodo_bp.delete(BASE + "/<int:deposition_id>/files/<int:file_id>")
def delete_file(deposition_id, file_id):
    store.delete_file(deposition_id, file_id)
    return "", 204
