from setuptools import setup, find_packages

setup(
    name="pyxml",
    version="1.0.0",
    description="Pure-Python XML/HTML processing library — a libxml2 analogue",
    long_description=open("README.md").read(),
    long_description_content_type="text/markdown",
    author="pyxml contributors",
    python_requires=">=3.10",
    packages=find_packages(exclude=["tests*"]),
    classifiers=[
        "Programming Language :: Python :: 3",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
        "Topic :: Text Processing :: Markup :: XML",
        "Topic :: Text Processing :: Markup :: HTML",
    ],
)
