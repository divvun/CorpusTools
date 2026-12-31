#   This program is free software: you can redistribute it and/or modify
#   it under the terms of the GNU General Public License as published by
#   the Free Software Foundation, either version 3 of the License, or
#   (at your option) any later version.
#
#   This program is distributed in the hope that it will be useful,
#   but WITHOUT ANY WARRANTY; without even the implied warranty of
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#   GNU General Public License for more details.
#
#   You should have received a copy of the GNU General Public License
#   along with this file. If not, see <http://www.gnu.org/licenses/>.
#
#   Copyright © 2012-2023 The University of Tromsø &
#                         the Norwegian Sámi Parliament
#   http://giellatekno.uit.no & http://divvun.no
#
"""This file contains classes to handle corpus filenames."""

import re
from dataclasses import InitVar, dataclass
from pathlib import Path
from typing import Iterator

from lxml import etree

from corpustools import xslsetter

CORPUS_DIR_RE = re.compile(
    r"(?P<parent>.*)/corpus-(?P<corpusdir>[^/]+)/(?P<corpusfile>.*)"
)


MODULES = [
    "correct-no-gs/converted",
    "goldstandard/converted",
    "stable/converted",
    "stable/tmx",
    "analysed",
    "converted",
    "korp_mono",
    "korp_tmx",
    "tmx",
]


def make_corpus_path(path: str, *, create_xsl: bool = True) -> "CorpusPath":
    """Returns a CorpusPath from a given path

    Args:
        path: a path to a corpus file
        create_xsl: write missing metadata to disk when the original exists

    Returns:
        A CorpusPath object

    Raises:
        ValueError: the path is not part of a corpus.
    """

    def fix_filepath(filepath: Path) -> Path:
        """Fix the filepath to be relative to the corpus root."""
        for module in MODULES:
            if filepath.as_posix().startswith(module):
                mod_len = len(module.split("/"))
                if module.endswith("tmx"):
                    mod_len += 1
                return Path().joinpath(*filepath.parts[mod_len:]).with_suffix("")

        if any(filepath.suffix == suffix for suffix in [".xsl", ".log"]):
            return Path(filepath).with_suffix("")

        return Path(filepath)

    corpus_match = CORPUS_DIR_RE.search(Path(path).resolve().as_posix())

    if not corpus_match:
        raise ValueError(f"File is not part of a corpus: {path}")

    corpus_dict = corpus_match.groupdict()
    lang, *dirsuffixes = corpus_dict["corpusdir"].replace("-orig", "").split("-")

    return CorpusPath(
        root=Path(corpus_dict["parent"]),
        lang=lang,
        dirsuffix="-".join(dirsuffixes),
        filepath=fix_filepath(Path(corpus_dict["corpusfile"])),
        create_xsl=create_xsl,
    )


@dataclass
class CorpusPath:
    """Map filenames in a corpus."""

    root: Path
    lang: str
    filepath: Path
    dirsuffix: str = ""
    create_xsl: InitVar[bool] = True

    def __post_init__(self, create_xsl: bool = True):
        """Initialise the metadata attribute."""
        self.metadata = xslsetter.MetadataHandler(self.xsl, create=True)

        if self.xsl.exists():
            return

        # If we do not have an xsl file, but we have an original file,
        # create the xsl file from the metadata
        if self.orig.exists():
            if create_xsl:
                self.metadata.write_file()
            return

        # If we do not have access to the -orig part of the corpus
        # at least read the parallel info from the converted doc
        if self.converted.exists():
            conv_xml = etree.parse(self.converted)
            for para_info in conv_xml.iter("parallel_text"):
                self.metadata.set_parallel_text(
                    language=para_info.attrib[
                        "{http://www.w3.org/XML/1998/namespace}lang"
                    ],
                    location=para_info.attrib["location"],
                )

    @property
    def orig_corpus_dir(self):
        return self.corpus_dir()

    @property
    def converted_corpus_dir(self):
        return self.corpus_dir(module="trigger_no_orig")

    @property
    def orig(self) -> Path:
        """Return the path of the original file."""
        return self.orig_corpus_dir / self.filepath

    @property
    def xsl(self) -> Path:
        """Return the path of the metadata file."""
        return self.orig.with_name(f"{self.orig.name}.xsl")

    @property
    def log(self) -> Path:
        """Return the path of the log file."""
        return self.converted.with_name(f"{self.converted.name}.log")

    def corpus_dir(
        self, module: str | None = None, corpus_lang: str | None = None
    ) -> Path:
        this_lang = self.lang if corpus_lang is None else corpus_lang
        return (
            self.root / f"corpus-{this_lang}"
            f"{'-orig' if module is None else ''}"
            f"{'-' + self.dirsuffix if self.dirsuffix else ''}"
        )

    def name(  # noqa: PLR0913
        self,
        module: str | None = None,
        corpus_lang: str | None = None,
        target_lang: str | None = None,
        filepath: str | Path | None = None,
        suffix: str | None = None,
    ) -> Path:
        """Returns a path based on the module and extension.

        Args:
            module (str): string containing some corpus module
            corpus_lang (str): corpus language, as a three letter language code
            target_lang (str): string containing the target language of a tmx
                file
            filepath (str | Path): path to the file
            suffix (str): file suffix
        """
        this_module = "" if module is None else module
        this_target_lang = "" if target_lang is None else target_lang
        this_filepath = (
            f"{self.filepath if filepath is None else filepath}"
            f"{'' if suffix is None else suffix}"
        )
        return (
            self.corpus_dir(module=module, corpus_lang=corpus_lang)
            / this_module
            / this_target_lang
            / this_filepath
        )

    @property
    def converted(self) -> Path:
        """Return the path to the converted file."""
        module = "converted"
        if self.metadata.get_variable("conversion_status") in [
            "correct",
            "goldstandard",
        ]:
            module = "goldstandard/converted"
        if self.metadata.get_variable("conversion_status") == "correct-no-gs":
            module = "correct-no-gs/converted"

        return self.name(module=module, suffix=".xml")

    @property
    def analysed(self) -> Path:
        """Return the path to analysed file."""
        return self.name(module="analysed", suffix=".xml")

    @property
    def korp_mono(self) -> Path:
        """Return the path to analysed file."""
        return self.name(module="korp_mono", suffix=".xml")

    def korp_tmx(self, target_language: str) -> Path:
        """Return the path to korp processed tmx file."""
        return self.name(
            module="korp_tmx",
            target_lang=target_language,
            suffix=".tmx",
        )

    def parallel(self, language: str) -> Path | None:
        """Check if there is a parallel for language.

        Args:
            language: language of the parallel file.

        Returns:
            (pathlib.Path): path to the parallel file if it exist, else None
        """

        parallel_languages = self.metadata.get_parallel_texts()
        parallel_language = parallel_languages.get(language)
        if parallel_language is None:
            return None

        return self.name(
            corpus_lang=language,
            filepath=self.filepath.with_name(parallel_language),
        )

    def parallels(self) -> Iterator[Path | None]:
        """Return paths to all parallel files.

        Yields:
            (str): path to the orig path of a parallel file.
        """
        return (
            self.parallel(language) for language in self.metadata.get_parallel_texts()
        )

    def tmx(self, target_language: str) -> Path:
        """Name of the tmx file.

        Args:
            target_language (str): language of the parallel

        Returns:
            (str): path to the tmx file
        """
        return self.name(
            module="tmx",
            target_lang=target_language,
            suffix=".tmx",
        )

    @property
    def tca2_input(self) -> Path:
        """Compute the name of the tca2 input file.

        Returns:
            (pathlib.Path): the name of the tca2 input file
        """
        # Ensure we have 20 bytes of leeway to let TCA2 append
        # lang_sent_new.txt without going over the 255 byte limit:
        origfilename = self.crop_to_bytes(self.filepath.name, (255 - 20))
        return Path("/tmp") / f"{origfilename}_{self.lang}.sent"

    @property
    def tca2_output(self) -> Path:
        """Compute the name of the tca2 output file.

        Returns:
            (pathlib.Path): the name of the tca2 output file
        """
        return self.tca2_input.with_name(
            self.tca2_input.name.replace(".sent", "_new.txt")
        )

    @property
    def tmp_filename(self) -> Path:
        return self.converted_corpus_dir / "tmp" / self.filepath.name

    @staticmethod
    def crop_to_bytes(name: str, max_bytes: int) -> str:
        """Ensure `name` is less than `max_bytes` bytes.

        Do not split name in the middle of a wide byte.
        """
        while len(name.encode("utf-8")) > max_bytes:
            name = name[:-1]
        return name

    def __getstate__(self) -> dict[str, object]:
        """Return the dictionary of state of this object, for pickle."""
        # note the .copy(), to not alter the instance dictionary
        d = self.__dict__.copy()

        # The .metadata attribute contains an lxml.ElementTree, which cannot
        # be picked. But, we can just restore it using __post_init__.
        del d["metadata"]

        return d

    def __setstate__(self, state: dict[str, object]):
        """Set the state of the object, after deserializing with pickle."""
        self.__dict__.update(state)

        # restore self.metadata, using self.__post_init__
        self.__post_init__()

    def is_convertable(self, goldstandard: bool) -> bool:
        metadata = self.metadata
        conversion_status = metadata.get_variable("conversion_status")
        if conversion_status is None:
            raise ValueError(f"No conversion_status set in {self.orig}")

        return (conversion_status in ["standard"] and not goldstandard) or (
            (
                conversion_status.startswith("correct")
                or conversion_status == "goldstandard"
            )
            and goldstandard
        )


def collect_files(entities: list[str], suffix: str) -> Iterator[Path]:
    """Collect files with the specified suffix."""
    for entity in entities:
        entity_path = Path(entity).resolve()
        if entity_path.is_file() and entity_path.suffix == suffix:
            yield entity_path
        else:
            for file_ in entity_path.rglob(f"*{suffix}"):
                yield file_
