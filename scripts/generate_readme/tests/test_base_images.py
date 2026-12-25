"""Check the base images displayed in generated asset READMEs."""

from ..writer import ReadmeWriter


def test_default_component_image(component_dir):
    """Include the implicit Python image used by the locked KFP SDK."""
    writer = ReadmeWriter(component_dir=component_dir)
    writer.generate(fix=True)
    assert "- `python:3.11`" in writer.readme_file.read_text(encoding="utf-8")


def test_component_base_image(component_dir):
    """Read a module constant without importing the component."""
    (component_dir / "component.py").write_text(
        '''
from kfp import dsl

IMAGE: str = "quay.io/example/train:1"
raise RuntimeError("README generation must not execute this module")

@dsl.component(base_image=IMAGE)
def train():
    """Train a model."""

IMAGE = "unrelated:latest"
'''
    )

    writer = ReadmeWriter(component_dir=component_dir)
    writer.generate(fix=True)
    assert "## Base Images\n\n- `quay.io/example/train:1`" in writer.readme_file.read_text(encoding="utf-8")


def test_dynamic_image_is_not_reported_as_default(component_dir):
    """Do not guess the image when decorator arguments are computed at runtime."""
    (component_dir / "component.py").write_text(
        '''
@dsl.component(**settings())
def train():
    """Train a model."""
'''
    )
    writer = ReadmeWriter(component_dir=component_dir)
    writer.generate(fix=True)
    assert "## Base Images" not in writer.readme_file.read_text(encoding="utf-8")


def test_pipeline_base_images(tmp_path):
    """List only called components' images, once each and in stable order."""
    component = tmp_path / "components" / "basic" / "train"
    component.mkdir(parents=True)
    (component / "component.py").write_text(
        '''
@dsl.component(base_image="quay.io/example/train:1")
def train():
    """Train a model."""
'''
    )
    pipeline = tmp_path / "pipelines" / "basic" / "training"
    pipeline.mkdir(parents=True)
    (pipeline / "metadata.yaml").write_text("name: training\n")
    (pipeline / "pipeline.py").write_text(
        '''
from kfp import dsl
from kfp_components.components.basic.train.component import train as fit

@dsl.component(base_image="python:3.12")
def prepare():
    pass

@dsl.component(base_image="python:3.12")
def clean():
    pass

@dsl.component(base_image="unused:1")
def unused():
    pass

@dsl.pipeline
def training():
    """Train twice."""
    fit()
    prepare()
    clean()
    fit()
'''
    )

    writer = ReadmeWriter(pipeline_dir=pipeline)
    writer.generate(fix=True)
    readme = writer.readme_file.read_text(encoding="utf-8")
    assert readme.partition("## Base Images\n\n")[2].partition("\n\n")[0].splitlines() == [
        "- `python:3.12`",
        "- `quay.io/example/train:1`",
    ]
    assert not writer.generate()


def test_no_base_images(pipeline_dir):
    """An empty pipeline should not have an empty heading."""
    writer = ReadmeWriter(pipeline_dir=pipeline_dir)
    writer.generate(fix=True)
    assert "## Base Images" not in writer.readme_file.read_text(encoding="utf-8")
