from locust import HttpUser, TaskSet, between, task
from splent_framework.environment.host import get_host_for_locust_testing


class PublicIndexBehavior(TaskSet):
    """Tráfico sobre la portada y el endpoint de salud de FutbolHub."""

    @task(4)
    def index(self):
        with self.client.get("/", name="/", catch_response=True) as response:
            if response.status_code != 200:
                response.failure(f"Public index failed: {response.status_code}")

    @task(1)
    def health(self):
        with self.client.get("/health", name="/health", catch_response=True) as response:
            if response.status_code != 200:
                response.failure(f"Health endpoint failed: {response.status_code}")


class PublicUser(HttpUser):
    tasks = [PublicIndexBehavior]
    wait_time = between(1, 3)
    host = get_host_for_locust_testing()
