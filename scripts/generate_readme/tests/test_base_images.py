"""Check the base images displayed in generated asset READMEs."""

import pytest
from kfp import compiler

from scripts.validate_base_images.validate_base_images import process_asset

from ..constants import EXIT_ERROR
from ..writer import ReadmeWriter


def test_default_component_image(component_dir):
    """Include the implicit Python image used by the locked KFP SDK."""
    writer = ReadmeWriter(component_dir=component_dir)
    writer.generate(fix=True)
    assert "- `python:3.11`" in writer.readme_file.read_text(encoding="utf-8")


def test_component_base_image(component_dir, monkeypatch):
    """Resolve an imported image supplied through decorator keyword arguments."""
    monkeypatch.syspath_prepend(str(component_dir))
    (component_dir / "image_settings.py").write_text('IMAGE = "quay.io/example/train:1"\n')
    (component_dir / "component.py").write_text(
        '''
from kfp import dsl
from image_settings import IMAGE

settings = {"base_image": IMAGE}

@dsl.component(**settings)
def train():
    """Train a model."""
'''
    )

    writer = ReadmeWriter(component_dir=component_dir)
    writer.generate(fix=True)
    assert "## Base Images\n\n- `quay.io/example/train:1`" in writer.readme_file.read_text(encoding="utf-8")


def test_pipeline_base_images(pipeline_dir, monkeypatch):
    """List images from imported and local tasks, once each and in stable order."""
    monkeypatch.syspath_prepend(str(pipeline_dir))
    (pipeline_dir / "training_tasks.py").write_text(
        '''
from kfp import dsl

@dsl.component(base_image="unused:1")
def unused():
    pass

@dsl.component(base_image="quay.io/example/train:1")
def train():
    """Train a model."""
'''
    )
    (pipeline_dir / "pipeline.py").write_text(
        '''
from kfp import dsl
import training_tasks

@dsl.component(base_image="python:3.12")
def prepare():
    pass

@dsl.pipeline
def training():
    """Train twice."""
    training_tasks.train()
    prepare()
    training_tasks.train()
'''
    )

    writer = ReadmeWriter(pipeline_dir=pipeline_dir)
    writer.generate(fix=True)
    readme = writer.readme_file.read_text(encoding="utf-8")
    assert readme.partition("## Base Images\n\n")[2].partition("\n\n")[0].splitlines() == [
        "- `python:3.12`",
        "- `quay.io/example/train:1`",
    ]
    assert not writer.generate()


def test_module_load_failure_preserves_readme(component_dir, caplog):
    """Report import errors before writing any documentation."""
    source = component_dir / "component.py"
    source.write_text('raise RuntimeError("missing settings")\n' + source.read_text())
    writer = ReadmeWriter(component_dir=component_dir)
    writer.readme_file.write_text("previous README")

    with pytest.raises(SystemExit) as exc:
        writer.generate(fix=True)

    assert exc.value.code == EXIT_ERROR
    assert "missing settings" in caplog.text
    assert writer.readme_file.read_text() == "previous README"
    assert not writer.category_index_file.exists()


def test_partial_compilation_failure(component_dir, monkeypatch, caplog, tmp_path):
    """CI still validates successful functions, but the README must be complete."""
    source = component_dir / "component.py"
    source.write_text(source.read_text() + "\n@dsl.component\ndef broken():\n    pass\n")

    compile_func = compiler.Compiler.compile

    def fail_one(self, func, path):
        if func.name == "broken":
            raise ValueError("invalid task")
        return compile_func(self, func, path)

    monkeypatch.setattr(compiler.Compiler, "compile", fail_one)
    asset = {"path": source, "module_path": str(source), "name": component_dir.name, "category": "test"}
    result = process_asset(asset, "component", str(tmp_path))
    assert result["compiled"]
    assert result["base_images"] == ["python:3.11"]
    assert "1/2 function(s) failed to compile (1 succeeded)" in result["errors"]

    writer = ReadmeWriter(component_dir=component_dir)
    with pytest.raises(SystemExit) as exc:
        writer.generate(fix=True)

    assert exc.value.code == EXIT_ERROR
    assert "invalid task" in caplog.text
    assert not writer.readme_file.exists()


def test_no_base_images(component_dir, monkeypatch):
    """A successful compilation with no container images omits the heading."""
    monkeypatch.setattr("scripts.lib.base_image.compile_and_get_yaml", lambda func, path: {"root": {}})
    writer = ReadmeWriter(component_dir=component_dir)
    writer.generate(fix=True)
    assert "## Base Images" not in writer.readme_file.read_text(encoding="utf-8")
