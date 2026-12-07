import random

from locust import HttpUser, TaskSet, between, task
from splent_framework.environment.host import get_host_for_locust_testing

SEARCH_TERMS = ["", "LaLiga", "Premier", "Serie A", "España", "openfootball", "nonexistent term"]
SORTINGS = ["newest", "oldest"]
COMPETITIONS = ["LaLiga", "Premier League", "Serie A"]
SEASONS = ["2024-25", "2023-24"]
COUNTRIES = ["España", "Inglaterra", "Italia"]
TEAMS = ["Sevilla FC", "Real Madrid", "FC Barcelona", "Arsenal", "Inter"]
TAG_SETS = [["futbol"], ["futbol", "LaLiga"], ["2024-25"], ["nonexistent-tag"]]

SHAREABLE_URLS = [
    {"competition": "LaLiga", "season": "2024-25", "country": "España"},
    {"competition": "Premier League", "country": "Inglaterra"},
    {"tags": "futbol,LaLiga", "min_matches": "300", "min_teams": "18"},
    {"author": "openfootball", "sorting": "oldest"},
    {"team": "Real Madrid", "season": "2024-25"},
]


class ExploreBehavior(TaskSet):
    """Carga sobre el buscador Explore de FutbolHub (#55).

    Cubre la carga de la página, búsquedas por POST con filtros de dominio
    (competición, temporada, país, equipo), filtros avanzados (autor, etiquetas,
    métricas) y apertura de URLs compartibles con query string.
    """

    @task(2)
    def open_explore_page(self):
        with self.client.get("/explore", name="/explore [GET]", catch_response=True) as response:
            if response.status_code != 200:
                response.failure(f"Unexpected status {response.status_code}")

    @task(3)
    def open_explore_shareable_url(self):
        """Abre una URL compartible con filtros en la query string (HTML y JSON)."""
        params = dict(random.choice(SHAREABLE_URLS))
        with self.client.get(
            "/explore",
            params=params,
            name="/explore [GET] shareable URL",
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure(f"Unexpected status {response.status_code}")

    @task(2)
    def open_explore_shareable_url_json(self):
        """Consulta directa JSON desde una URL compartible con filtros."""
        params = dict(random.choice(SHAREABLE_URLS))
        params["format"] = "json"
        with self.client.get(
            "/explore",
            params=params,
            name="/explore [GET] shareable URL (JSON)",
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure(f"Unexpected status {response.status_code}")

    @task(4)
    def search_by_domain_filters(self):
        """Búsqueda combinando filtros de dominio de fútbol."""
        payload = {
            "competition": random.choice(COMPETITIONS),
            "season": random.choice(SEASONS),
            "country": random.choice(COUNTRIES),
            "sorting": random.choice(SORTINGS),
        }
        with self.client.post(
            "/explore",
            json=payload,
            name="/explore [POST] domain filters",
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure(f"Unexpected status {response.status_code}")

    @task(3)
    def search_by_team(self):
        """Filtro por equipo participante en los partidos CSV del dataset."""
        payload = {"team": random.choice(TEAMS), "sorting": "newest"}
        with self.client.post(
            "/explore",
            json=payload,
            name="/explore [POST] team filter",
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure(f"Unexpected status {response.status_code}")

    @task(3)
    def search_by_tags_and_metrics(self):
        """Búsqueda avanzada por varias etiquetas, autor y métricas del dataset."""
        payload = {
            "query": random.choice(SEARCH_TERMS),
            "tags": random.choice(TAG_SETS),
            "min_matches": 100,
            "max_matches": 500,
            "min_teams": 18,
            "max_teams": 22,
            "sorting": random.choice(SORTINGS),
        }
        with self.client.post(
            "/explore",
            json=payload,
            name="/explore [POST] tags & metrics",
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure(f"Unexpected status {response.status_code}")

    @task(2)
    def search_with_empty_filters(self):
        """Búsqueda sin filtros (catálogo completo)."""
        with self.client.post(
            "/explore",
            json={},
            name="/explore [POST] no filters",
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure(f"Unexpected status {response.status_code}")


class ExploreUser(HttpUser):
    tasks = [ExploreBehavior]
    wait_time = between(1, 3)
    host = get_host_for_locust_testing()
