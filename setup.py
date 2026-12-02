"""Shim for older pip/setuptools that cannot read [project] from pyproject.toml.

Newer tools use pyproject.toml; this only repeats what an editable install needs.
"""

from setuptools import find_packages, setup

setup(
    name="email-waterfall",
    version="0.1.0",
    package_dir={"": "src"},
    packages=find_packages("src"),
    python_requires=">=3.9",
)
