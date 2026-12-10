from setuptools import find_namespace_packages, setup

PACKAGE = "automaton_commons"

setup(
    package_dir={"": "."},
    packages=find_namespace_packages(include=[PACKAGE, f"{PACKAGE}.*"], exclude=["*__pycache__*"]),
)
