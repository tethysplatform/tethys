import json

import pytest
from django import forms
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile, TemporaryUploadedFile
import io
from PIL import Image

from tethys_apps.models import TethysApp
from tethys_basemaps.forms import (
    BasemapCaptureForm,
    BasemapImageSourceForm,
    TethysAppBasemapsForm,
)
from tethys_basemaps.models import (
    BasemapCapture,
    BasemapImage,
    BasemapImageSource,
    PortalBasemapSource,
)


def clean_georeference(raw):
    form = BasemapImageSourceForm()
    form.cleaned_data = {"georeference": raw}
    return form.clean_georeference()


def test_tethys_app_basemaps_form_choices(db):
    PortalBasemapSource.objects.create(
        name="A Source", basemap_type=PortalBasemapSource.BasemapSourceType.XYZ
    )
    BasemapCapture.objects.create(
        name="B Capture",
        min_zoom=0,
        max_zoom=1,
        status=BasemapCapture.StatusChoices.READY,
    )
    BasemapImage.objects.create(
        name="C Image",
        status=BasemapImage.StatusChoices.READY,
        generated_file="test/path/generated_file.tif",
    )
    BasemapCapture.objects.create(
        name="D Capture Processing",
        min_zoom=0,
        max_zoom=1,
        status=BasemapCapture.StatusChoices.PROCESSING,
    )
    BasemapImage.objects.create(
        name="E Image Failed", status=BasemapImage.StatusChoices.FAILED
    )

    form = TethysAppBasemapsForm()

    choices = form.fields["portal_basemaps"].queryset
    assert list(choices.values_list("name", flat=True)) == [
        "A Source",
        "B Capture",
        "C Image",
    ]


def test_tethys_app_basemaps_form_initial_for_existing_app(db):
    app = TethysApp.objects.create(name="Basemap Test App", package="basemap_test_app")
    source = PortalBasemapSource.objects.create(
        name="A Source", basemap_type=PortalBasemapSource.BasemapSourceType.XYZ
    )
    app.portal_basemaps.add(source)

    form = TethysAppBasemapsForm(instance=app)

    initial = form.fields["portal_basemaps"].initial
    assert list(initial.values_list("name", flat=True)) == ["A Source"]


def test_tethys_app_basemaps_form_no_initial_for_new_app(db):
    form = TethysAppBasemapsForm()

    assert form.fields["portal_basemaps"].initial is None


def test_basemap_image_source_form_init_no_georeference():
    form = BasemapImageSourceForm(instance=BasemapImageSource())

    assert "georeference" not in form.initial
    assert form._saved_georeference == (None, None)


def test_basemap_image_source_form_init_with_georeference():
    instance = BasemapImageSource(
        georeference_epsg=4326, georeference_bounds=[0, 0, 1, 1]
    )

    form = BasemapImageSourceForm(instance=instance)

    assert json.loads(form.initial["georeference"]) == {
        "epsg": 4326,
        "bounds": [0, 0, 1, 1],
    }
    assert form._saved_georeference == (4326, [0, 0, 1, 1])


def test_basemap_image_source_form_init_defaults_epsg():
    instance = BasemapImageSource(georeference_bounds=[0, 0, 1, 1])

    form = BasemapImageSourceForm(instance=instance)

    assert json.loads(form.initial["georeference"])["epsg"] == 3857


def test_clean_georeference_empty():
    assert clean_georeference("") is None


def test_clean_georeference_valid():
    raw = json.dumps({"epsg": "4326", "bounds": ["0", "0", "1", "1"]})

    assert clean_georeference(raw) == {"epsg": 4326, "bounds": [0.0, 0.0, 1.0, 1.0]}


def test_clean_georeference_default_epsg():
    raw = json.dumps({"bounds": [0, 0, 1, 1]})

    assert clean_georeference(raw)["epsg"] == 3857


def test_clean_georeference_invalid_json():
    with pytest.raises(
        forms.ValidationError, match="Couldn't read the image placement"
    ):
        clean_georeference("not json")


def test_clean_georeference_missing_bounds():
    raw = json.dumps({"epsg": 4326})

    with pytest.raises(
        forms.ValidationError, match="Couldn't read the image placement"
    ):
        clean_georeference(raw)


def test_clean_georeference_invalid_number_of_bounds():
    raw = json.dumps({"bounds": [0, 0, 1]})

    with pytest.raises(forms.ValidationError, match="needs 4 values, but got 3"):
        clean_georeference(raw)


def test_clean_georeference_no_width():
    raw = json.dumps({"bounds": [0, 0, 0, 1]})

    with pytest.raises(forms.ValidationError, match="has no width or height"):
        clean_georeference(raw)


def test_clean_georeference_flipped():
    raw = json.dumps({"bounds": [1, 0, 0, 1]})

    with pytest.raises(forms.ValidationError, match="is flipped"):
        clean_georeference(raw)


def test_georeference_changed():
    instance = BasemapImageSource(
        georeference_epsg=4326, georeference_bounds=[0, 0, 1, 1]
    )
    form = BasemapImageSourceForm(instance=instance)
    form.cleaned_data = {"georeference": {"epsg": 4326, "bounds": [0, 0, 2, 2]}}

    assert form.georeference_changed is True


def test_georeference_not_changed():
    instance = BasemapImageSource(
        georeference_epsg=4326, georeference_bounds=[0, 0, 1, 1]
    )
    form = BasemapImageSourceForm(instance=instance)
    form.cleaned_data = {"georeference": {"epsg": 4326, "bounds": [0, 0, 1, 1]}}

    assert form.georeference_changed is False


def test_georeference_changed_no_georeference():
    form = BasemapImageSourceForm(instance=BasemapImageSource())
    form.cleaned_data = {"georeference": None}

    assert form.georeference_changed is False


def test_basemap_image_source_form_save(db):
    image = BasemapImage.objects.create(name="Test Image")
    source = BasemapImageSource(basemap=image, source_file="original/test.png")
    data = {
        "order": "0",
        "georeference": json.dumps({"epsg": 4326, "bounds": [0, 0, 1, 1]}),
    }
    form = BasemapImageSourceForm(data=data, instance=source)
    assert form.is_valid(), form.errors

    instance = form.save()

    saved = BasemapImageSource.objects.get(pk=instance.pk)
    assert saved.georeference_epsg == 4326
    assert saved.georeference_bounds == [0.0, 0.0, 1.0, 1.0]


def test_basemap_image_source_form_save_no_commit(db):
    image = BasemapImage.objects.create(name="Test Image")
    source = BasemapImageSource(basemap=image, source_file="original/test.png")
    data = {
        "order": "0",
        "georeference": json.dumps({"epsg": 4326, "bounds": [0, 0, 1, 1]}),
    }
    form = BasemapImageSourceForm(data=data, instance=source)
    assert form.is_valid(), form.errors

    instance = form.save(commit=False)

    assert instance.pk is None
    assert instance.georeference_epsg == 4326


def test_basemap_image_source_form_save_without_georeference(db):
    image = BasemapImage.objects.create(name="Test Image")
    source = BasemapImageSource(basemap=image, source_file="original/test.png")
    form = BasemapImageSourceForm(
        data={"order": "0", "georeference": ""}, instance=source
    )
    assert form.is_valid(), form.errors

    instance = form.save(commit=False)

    assert instance.georeference_epsg is None
    assert instance.georeference_bounds is None


def test_basemap_image_source_form_save_new_file_clears_georeference(db):
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4)).save(buffer, "PNG")
    upload = SimpleUploadedFile("new.png", buffer.getvalue())
    source = BasemapImageSource(
        source_file="original/old.png",
        georeference_epsg=4326,
        georeference_bounds=[0, 0, 1, 1],
    )
    form = BasemapImageSourceForm(
        data={"order": "0", "georeference": ""},
        files={"source_file": upload},
        instance=source,
    )
    assert form.is_valid(), form.errors

    instance = form.save(commit=False)

    assert instance.georeference_epsg is None
    assert instance.georeference_bounds is None


def test_basemap_capture_form_fields():
    form = BasemapCaptureForm()

    rate = form.fields["max_requests_per_second"]
    assert not rate.required
    assert rate.min_value == 1
    assert rate.max_value == settings.BASEMAP_CAPTURE_MAX_RATE


def test_basemap_capture_form_valid(db):
    data = {"name": "Test Capture", "min_zoom": 0, "max_zoom": 5}

    form = BasemapCaptureForm(data=data)

    assert form.is_valid(), form.errors


def test_basemap_capture_form_rate_too_low(db):
    data = {
        "name": "Test Capture",
        "min_zoom": 0,
        "max_zoom": 5,
        "max_requests_per_second": 0,
    }

    form = BasemapCaptureForm(data=data)

    assert not form.is_valid()
    assert "max_requests_per_second" in form.errors


def test_clean_source_file_in_memory_upload(db):
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4)).save(buffer, "PNG")
    upload = SimpleUploadedFile("test.png", buffer.getvalue())
    form = BasemapImageSourceForm(
        data={"order": "0", "georeference": ""},
        files={"source_file": upload},
        instance=BasemapImageSource(),
    )

    assert form.is_valid(), form.errors
    assert form.cleaned_data["source_file"] is upload
    assert upload.tell() == 0


def test_clean_source_file_temporary_upload(db):
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4)).save(buffer, "PNG")
    content = buffer.getvalue()
    upload = TemporaryUploadedFile("test.png", "image/png", len(content), None)
    upload.write(content)
    upload.flush()
    form = BasemapImageSourceForm(
        data={"order": "0", "georeference": ""},
        files={"source_file": upload},
        instance=BasemapImageSource(),
    )

    try:
        assert form.is_valid(), form.errors
        assert form.cleaned_data["source_file"] is upload
        assert upload.tell() == 0
    finally:
        upload.close()


def test_clean_source_file_not_an_image(db):
    upload = SimpleUploadedFile("notes.txt", b"not an image")
    form = BasemapImageSourceForm(
        data={"order": "0", "georeference": ""},
        files={"source_file": upload},
        instance=BasemapImageSource(),
    )

    assert not form.is_valid()
    assert form.errors["source_file"] == [
        '"notes.txt" isn\'t an image format that can be used. '
        "Use a PNG, JPEG, WebP or GeoTIFF."
    ]
    assert upload.tell() == 0


def test_needs_regeneration_empty_extra_row():
    form = BasemapImageSourceForm(
        data={"order": "0", "georeference": ""},
        instance=BasemapImageSource(),
        empty_permitted=True,
        use_required_attribute=False,
    )
    assert form.is_valid(), form.errors

    assert form.needs_regeneration is False


def test_needs_regeneration_order_changed(db):
    source = BasemapImageSource(source_file="original/test.png", order=0)
    form = BasemapImageSourceForm(
        data={"order": "1", "georeference": ""}, instance=source
    )
    assert form.is_valid(), form.errors

    assert form.needs_regeneration is True
