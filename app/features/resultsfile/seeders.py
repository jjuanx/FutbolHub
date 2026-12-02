import os
import shutil
from pathlib import Path

from splent_framework.seeders.BaseSeeder import BaseSeeder

from app.features.auth.models import User
from app.features.dataset.csv_validator import validate_results_csv
from app.features.dataset.models import Author, DSMetaData, DSMetrics, FootballDataSet, PublicationType
from app.features.dataset.services import calculate_checksum_and_size
from app.features.hubfile.models import Hubfile
from app.features.resultsfile.models import ResultsFile

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "dataset" / "csv_examples"
DATA_SOURCE = "https://github.com/openfootball/football.json"

# (competition, country, season, DOI suffix, CSV files)
FOOTBALL_EXAMPLES = [
    ("LaLiga", "España", "2024-25", "laliga-2024-25", ["laliga_2024_25_ida.csv", "laliga_2024_25_vuelta.csv"]),
    ("LaLiga", "España", "2023-24", "laliga-2023-24", ["laliga_2023_24.csv"]),
    ("Premier League", "Inglaterra", "2024-25", "premier-league-2024-25", ["premier_league_2024_25.csv"]),
    ("Serie A", "Italia", "2023-24", "serie-a-2023-24", ["serie_a_2023_24.csv"]),
]


class ResultsFileSeeder(BaseSeeder):
    """Football datasets built from the example CSV files (#23)."""

    priority = 3  # after the users (1) and the UVL datasets (2)

    def run(self):
        users = [User.query.filter_by(email=f"user{n}@example.com").first() for n in (1, 2)]
        if not all(users):
            raise Exception("Users not found. Please seed users first.")

        for index, example in enumerate(FOOTBALL_EXAMPLES):
            self._seed_dataset(users[index % len(users)], *example)

    def _seed_dataset(self, user, competition, country, season, doi_suffix, filenames):
        results_files = []
        teams = set()
        for filename in filenames:
            path = EXAMPLES_DIR / filename
            result = validate_results_csv(path, season=season)
            if not result.is_valid:
                raise ValueError(f"{filename} is not a valid results file: {result.errors[:3]}")
            teams.update(result.teams)
            checksum, size = calculate_checksum_and_size(path)
            results_files.append(
                ResultsFile(
                    number_of_matches=len(result.matches),
                    files=[Hubfile(name=filename, checksum=checksum, size=size)],
                )
            )

        title = f"{competition} {season}"
        meta_data = DSMetaData(
            title=title,
            description=f"Resultados de todos los partidos de {title} ({country}).",
            publication_type=PublicationType.OTHER,
            dataset_doi=f"10.1234/{doi_suffix}",
            tags=f"futbol, {competition}, {season}",
            ds_metrics=DSMetrics(
                number_of_matches=sum(results_file.number_of_matches for results_file in results_files),
                number_of_teams=len(teams),
            ),
            authors=[Author(name="openfootball", affiliation="openfootball/football.json")],
        )
        dataset = FootballDataSet(
            user_id=user.id,
            ds_meta_data=meta_data,
            competition=competition,
            country=country,
            season=season,
            number_of_teams=len(teams),
            data_source=DATA_SOURCE,
            results_files=results_files,
        )
        self.seed([dataset])

        folder = os.path.join(os.getenv("WORKING_DIR", ""), "uploads", f"user_{user.id}", f"dataset_{dataset.id}")
        os.makedirs(folder, exist_ok=True)
        for filename in filenames:
            shutil.copy(EXAMPLES_DIR / filename, folder)
