from flask_restful import Resource
from splent_framework.serialisers.serializer import Serializer

from app.features.dataset.repositories import BaseDatasetRepository
from app.features.dataset.services import DSStatsService

file_fields = {"file_id": "id", "file_name": "name", "size": "get_formatted_size"}
file_serializer = Serializer(file_fields)

dataset_fields = {
    "dataset_id": "id",
    "created": "created_at",
    "name": "name",
    "doi": "get_uvlhub_doi",
    "files": "files",
    "downloads": "get_downloads_count",
    "views": "get_views_count",
}

dataset_serializer = Serializer(dataset_fields, related_serializers={"files": file_serializer})


class DataSetResource(Resource):
    """Datasets of every type, UVL and football (#60).

    Read-only on purpose: the API has no authentication, so it must not create, change or delete datasets.
    """

    def get(self, id=None):
        repository = BaseDatasetRepository()
        if id is None:
            return {"items": [dataset_serializer.serialize(dataset) for dataset in repository.get_all()]}, 200
        dataset = repository.get_by_id(id)
        if dataset is None:
            return {"message": "DataSet not found"}, 404
        return dataset_serializer.serialize(dataset), 200


class DataSetStatsResource(Resource):
    """Unique downloads and visits of one dataset: totals and a per-month breakdown (#44)."""

    def get(self, id):
        if BaseDatasetRepository().get_by_id(id) is None:
            return {"message": "DataSet not found"}, 404
        return DSStatsService().get_stats(id), 200


def init_blueprint_api(api):
    """Function to register resources with the provided Flask-RESTful Api instance."""
    api.add_resource(DataSetResource, "/api/v1/datasets/", endpoint="datasets")
    api.add_resource(DataSetResource, "/api/v1/datasets/<int:id>", endpoint="dataset")
    api.add_resource(DataSetStatsResource, "/api/v1/datasets/<int:id>/stats", endpoint="dataset_stats")
