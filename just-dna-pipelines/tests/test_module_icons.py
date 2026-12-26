"""A module's own icon in the report (Anton, 2026-12-25)."""

import base64
import io
import re
from pathlib import Path

import pytest
import yaml
from PIL import Image

from just_dna_pipelines import module_config
from just_dna_pipelines.annotation import module_icons
from just_dna_pipelines.annotation.report_logic import report_environment
from just_dna_pipelines.module_config import DEFAULT_ICON, ModuleMetadata
from just_dna_pipelines.species import SPECIES


@pytest.fixture
def unconfigured(monkeypatch):
    monkeypatch.setattr(module_icons, "get_module_meta", lambda name: ModuleMetadata(icon=DEFAULT_ICON, color="#123456"))


def test_the_manifest_s_icon_is_drawn_in_its_colour(unconfigured) -> None:
    icon = module_icons.module_icon("m", "heart", "#db2828")
    assert (icon["name"], icon["colour"]) == ("heart", "#db2828") and icon["path"].startswith("M")
    assert module_icons.module_icon("m", "droplets", "#fbbd08")["name"] == "tint"          # another spelling


@pytest.mark.parametrize("name", [None, "", DEFAULT_ICON, "no-such-icon", "<script>"])
def test_a_module_that_chose_none_gets_the_plain_helix(unconfigured, name) -> None:
    icon = module_icons.module_icon("m", name, "#db2828")
    assert (icon["name"], icon["colour"]) == ("dna", "#486581")          # never the format's database cylinder


def test_every_icon_modules_yaml_and_the_report_s_own_tabs_name_can_be_drawn() -> None:
    for key, meta in module_icons._shipped_metadata().items():
        assert module_icons.draw_icon(meta["icon"], meta["color"]), f"{key}: {meta['icon']}"
        assert meta["icon"] != DEFAULT_ICON, key
    assert all(module_icons.section_icons().values())


def test_an_installed_module_s_own_entry_without_an_icon_does_not_hide_the_shipped_one(unconfigured) -> None:
    """Installing writes the manifest's title and colour under the same key, with the format's default icon."""
    assert module_icons.module_icon("just_dna_seq__bones_joints_pain", DEFAULT_ICON, "#6435c9")["name"] == "bone"


def test_a_module_s_own_logo_is_carried_small_and_a_broken_one_is_left_out(tmp_path) -> None:
    assert module_icons.module_logo(tmp_path) is None and module_icons.module_logo(None) is None
    Image.effect_noise((602, 542), 80).save(tmp_path / "logo.png")
    address = module_icons.module_logo(tmp_path)
    with Image.open(io.BytesIO(base64.b64decode(address.split(",", 1)[1]))) as small:
        assert small.format == "PNG" and max(small.size) == 112
    html = report_environment().get_template("longevity_report.html.j2").module.module_icon_svg(
        {**module_icons.module_icon("m", "heart", None), "logo": address})
    assert html.startswith("<img") and 'alt=""' in html and "<svg" not in html
    (tmp_path / "logo.png").write_bytes(b"no picture")
    assert module_icons.module_logo(tmp_path) is None


def test_both_shipped_modules_yaml_give_the_same_icons() -> None:
    root = Path(__file__).parents[2] / "modules.yaml"
    packaged = Path(module_config.__file__).parent / "modules.yaml"
    icons = [{k: m["icon"] for k, m in yaml.safe_load(f.read_text())["module_metadata"].items() if "__" in k} for f in (root, packaged)]
    assert icons[0] and icons[0] == icons[1]


def test_modules_yaml_s_icon_stands_in_for_a_manifest_without_one(monkeypatch) -> None:
    monkeypatch.setattr(module_icons, "get_module_meta", lambda name: ModuleMetadata(icon="heart-pulse", color="red;x:1"))
    icon = module_icons.module_icon("m", DEFAULT_ICON, "#db2828")
    assert icon["name"] == "heartbeat" and re.fullmatch(r"#[0-9a-f]{6}", icon["colour"])   # an odd colour never reaches the style


def test_the_heading_macro_draws_it_as_decoration(unconfigured) -> None:
    macro = report_environment().get_template("longevity_report.html.j2").module.module_icon_svg
    html = macro(module_icons.module_icon("m", "brain", "#a333c8"))
    assert 'aria-hidden="true"' in html and 'data-icon="brain"' in html and macro(None).strip() == ""


def test_every_known_species_has_an_icon_and_a_heading_states_species_and_reference_genome() -> None:
    """Anton, 2026-12-26: "modules should have an icon of the species"."""
    assert set(module_icons._species_drawings()) == {s.id for s in SPECIES}
    macro = report_environment().get_template("longevity_report.html.j2").module.module_for
    made_for = lambda species, assembly: {"made_for": module_icons.made_for(species, assembly)}
    text = lambda html: re.sub(r"<[^>]+>", "", html).strip()
    dog = macro(made_for("canis_lupus_familiaris", "CanFam3.1"))
    assert text(dog) == "Dog · CanFam3.1" and "#c27c2c" in dog and "<path" in dog
    assert text(macro(made_for("homo_sapiens", "GRCh38"))) == "Human · GRCh38"
    # Unknown is said, never drawn as human; a module this machine no longer has states nothing.
    unknown = macro(made_for("", "XYZ1"))
    assert text(unknown) == "Species not known · XYZ1" and "<svg" not in unknown
    assert "<b>" not in macro(made_for("<b>x</b>", "")) and macro(None).strip() == ""
    assert macro({}).strip() == ""
