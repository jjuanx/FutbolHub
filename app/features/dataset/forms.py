from flask_wtf import FlaskForm
from wtforms import (
    FieldList,
    FormField,
    MultipleFileField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import URL, DataRequired, Length, Optional

from app.features.dataset.models import PublicationType


class AuthorForm(FlaskForm):
    name = StringField("Name", validators=[DataRequired()])
    affiliation = StringField("Affiliation")
    orcid = StringField("ORCID")
    gnd = StringField("GND")

    class Meta:
        csrf = False  # disable CSRF because is subform

    def get_author(self):
        return {
            "name": self.name.data,
            "affiliation": self.affiliation.data,
            "orcid": self.orcid.data,
        }


class FeatureModelForm(FlaskForm):
    uvl_filename = StringField("UVL Filename", validators=[DataRequired()])
    title = StringField("Title", validators=[Optional()])
    desc = TextAreaField("Description", validators=[Optional()])
    publication_type = SelectField(
        "Publication type",
        choices=[(pt.value, pt.name.replace("_", " ").title()) for pt in PublicationType],
        validators=[Optional()],
    )
    publication_doi = StringField("Publication DOI", validators=[Optional(), URL()])
    tags = StringField("Tags (separated by commas)")
    version = StringField("UVL Version")
    authors = FieldList(FormField(AuthorForm))

    class Meta:
        csrf = False  # disable CSRF because is subform

    def get_authors(self):
        return [author.get_author() for author in self.authors]

    def get_fmmetadata(self):
        return {
            "uvl_filename": self.uvl_filename.data,
            "title": self.title.data,
            "description": self.desc.data,
            "publication_type": self.publication_type.data,
            "publication_doi": self.publication_doi.data,
            "tags": self.tags.data,
            "uvl_version": self.version.data,
        }


class DataSetForm(FlaskForm):
    title = StringField("Title", validators=[DataRequired()])
    desc = TextAreaField("Description", validators=[DataRequired()])
    publication_type = SelectField(
        "Publication type",
        choices=[(pt.value, pt.name.replace("_", " ").title()) for pt in PublicationType],
        validators=[DataRequired()],
    )
    publication_doi = StringField("Publication DOI", validators=[Optional(), URL()])
    dataset_doi = StringField("Dataset DOI", validators=[Optional(), URL()])
    tags = StringField("Tags (separated by commas)")
    authors = FieldList(FormField(AuthorForm))
    feature_models = FieldList(FormField(FeatureModelForm), min_entries=1)

    submit = SubmitField("Submit")

    def get_dsmetadata(self):

        publication_type_converted = self.convert_publication_type(self.publication_type.data)

        return {
            "title": self.title.data,
            "description": self.desc.data,
            "publication_type": publication_type_converted,
            "publication_doi": self.publication_doi.data,
            "dataset_doi": self.dataset_doi.data,
            "tags": self.tags.data,
        }

    def convert_publication_type(self, value):
        for pt in PublicationType:
            if pt.value == value:
                return pt.name
        return "NONE"

    def get_authors(self):
        return [author.get_author() for author in self.authors]

    def get_feature_models(self):
        return [fm.get_feature_model() for fm in self.feature_models]


class EditDataSetForm(FlaskForm):
    """Metadata an owner can edit once a dataset exists (#37).

    Authors, files and the DOI are not editable here. The football fields are only shown, and only
    applied, when the dataset is a football one.
    """

    title = StringField("Title", validators=[DataRequired(), Length(max=120)])
    desc = TextAreaField("Description", validators=[DataRequired()])
    publication_type = SelectField(
        "Publication type",
        choices=[(pt.value, pt.name.replace("_", " ").title()) for pt in PublicationType],
        validators=[DataRequired()],
    )
    publication_doi = StringField("Publication DOI", validators=[Optional(), URL(), Length(max=120)])
    tags = StringField("Tags (separated by commas)", validators=[Optional(), Length(max=120)])
    competition = StringField("Competition", validators=[Optional(), Length(max=120)])
    country = StringField("Country", validators=[Optional(), Length(max=120)])
    data_source = StringField("Source of the data", validators=[Optional(), Length(max=255)])

    submit = SubmitField("Save changes")

    @classmethod
    def from_dataset(cls, dataset):
        meta = dataset.ds_meta_data
        return cls(
            title=meta.title,
            desc=meta.description,
            publication_type=meta.publication_type.value,
            publication_doi=meta.publication_doi,
            tags=meta.tags,
            competition=getattr(dataset, "competition", None),
            country=getattr(dataset, "country", None),
            data_source=getattr(dataset, "data_source", None),
        )

    def get_changes(self):
        """The submitted values, keyed by the model attribute they edit."""
        return {
            "title": self.title.data,
            "description": self.desc.data,
            "publication_type": PublicationType(self.publication_type.data),
            "publication_doi": self.publication_doi.data,
            "tags": self.tags.data,
            "competition": self.competition.data,
            "country": self.country.data,
            "data_source": self.data_source.data,
        }


class ResultsFileForm(FlaskForm):
    filename = StringField("CSV filename", validators=[DataRequired(), Length(max=120)])

    class Meta:
        csrf = False  # disable CSRF because is subform


class FootballDataSetForm(FlaskForm):
    """Metadata of a football dataset: one season of a competition, in one or more results CSV files (#18)."""

    title = StringField("Title", validators=[DataRequired(), Length(max=120)])
    desc = TextAreaField("Description", validators=[DataRequired()])
    competition = StringField("Competition", validators=[DataRequired(), Length(max=120)])
    country = StringField("Country", validators=[DataRequired(), Length(max=120)])
    season = StringField("Season (e.g. 2024-25)", validators=[DataRequired(), Length(max=9)])
    number_of_teams = StringField("Number of teams", validators=[DataRequired()])
    data_source = StringField("Source of the data", validators=[DataRequired(), Length(max=255)])
    tags = StringField("Tags (separated by commas)", validators=[Length(max=120)])
    authors = FieldList(FormField(AuthorForm))
    results_files = FieldList(FormField(ResultsFileForm), min_entries=1)

    submit = SubmitField("Submit")

    def get_dsmetadata(self):
        return {"title": self.title.data, "description": self.desc.data, "tags": self.tags.data}

    def get_authors(self):
        return [author.get_author() for author in self.authors]


class NewVersionForm(FlaskForm):
    """A new version of a football dataset (#35): CSV files to add or replace, and the ones to remove.

    The files to remove arrive as ``remove`` checkboxes, one per current file. The CSRF token of the
    form protects the whole request.
    """

    files = MultipleFileField("CSV files to add or replace")
    submit = SubmitField("Publish new version")
