# What counts as a licence text, and which full texts a source file asks for
# by its SPDX identifiers.
import re
import sys

# What only the full text of a licence has, by its SPDX identifier without
# "-only", "-or-later" or "+". A build that reads another one stops: add it.
FULL = {
    'Apache-2.0': r'Apache License Version 2\.0, January 2004 .*END OF TERMS AND CONDITIONS',
    'BSD-3-Clause': r'Redistribution and use in source and binary forms.* endorse or promote products derived from .*"AS IS"',
    'BSL-1.0': r'Boost Software License - Version 1\.0 .*THE SOFTWARE IS PROVIDED "AS IS"',
    'GPL-1.0': r'GNU GENERAL PUBLIC LICENSE Version 1, February 1989 .*END OF TERMS AND CONDITIONS',
    'GPL-2.0': r'GNU GENERAL PUBLIC LICENSE Version 2, June 1991 .*END OF TERMS AND CONDITIONS',
    'LGPL-2.1': r'GNU LESSER GENERAL PUBLIC LICENSE Version 2\.1, February 1999 .*END OF TERMS AND CONDITIONS',
    'Linux-syscall-note': r'user programs that use kernel services by normal system calls',
    # The Boost licence and SGI's have most of its sentences too.
    'MIT': r'Permission is hereby granted, free of charge, to any person obtaining a .*'
           r'The above copyright notice and this permission notice .*THE SOFTWARE IS PROVIDED "AS IS"',
    'SGI-B-2.0': r'SGI FREE SOFTWARE LICENSE B \(Version 2\.0.*THE SOFTWARE IS PROVIDED "AS IS"',
}
TAG = re.compile('SPDX-License-Identifier:', re.IGNORECASE)
NAME = re.compile(r'[A-Za-z0-9][\w.+-]*')
OPERATORS = ('AND', 'OR', 'WITH')
# Where a tag may end before its line does: with its comment, or with the
# string in a script that writes source files.
END = re.compile(r"""\s*(\*+/.*|-->.*|\\n.*|["']+[^"']*)$""")
GOES_ON = re.compile(rf'[\s/*#;-]*({"|".join(OPERATORS)})\b', re.IGNORECASE)
short = set()


def words(path):
    """Without the stars of a comment, and with one kind of quotation marks."""
    text = re.sub(r"``|''|[“”]", '"', path.read_text(errors='replace'))
    return [word for word in text.split() if word != '*']


def is_text(path):
    """Not an empty file, nor one that only points to another, as the
    "../LICENSE" that a symbolic link becomes in some archives. Names what it
    turns down, once, because a real text can be short too."""
    if not path.is_file():
        return False
    count = len(words(path))
    if count < 20 and path not in short:
        short.add(path)
        print(f'{path} is not taken as a licence text: {count} of at least 20 words', file=sys.stderr)
    return count >= 20


def any_text(directory):
    files = [path for path in directory.rglob('*') if path.is_file()]
    return any(len(words(path)) >= 20 for path in files) or any([is_text(path) for path in files])


def identifiers(source, path):
    """The licences and exceptions the SPDX tags of a source file name. Stops at
    a tag that is not an SPDX expression from its start to its end."""
    found, lines = set(), source.split('\n')
    for line, following in zip(lines, [*lines[1:], '']):
        for rest in TAG.split(line)[1:]:
            expression = END.sub('', rest)
            shape = ''.join(NAME.sub(lambda name: name[0].upper() if name[0].upper() in OPERATORS else 'x', expression).split())
            while (shorter := re.sub(rf'\(x\)|x(?:/|{"|".join(OPERATORS)})x', 'x', shape)) != shape:
                shape = shorter
            if shape != 'x' or expression == rest and GOES_ON.match(following):
                sys.exit(f'{path}: cannot tell which licences this line names: {line.strip()}')
            found.update(name for name in NAME.findall(expression) if name.upper() not in OPERATORS)
    return {re.sub(r'(-only|-or-later|\+)$', '', name) for name in found}


def without_full_text(names, texts):
    """The identifiers whose full text is in none of these files."""
    texts = [' '.join(words(path)) for path in texts]
    return [name for name in sorted(names)
            if name not in FULL or not any(re.search(FULL[name], text, re.IGNORECASE) for text in texts)]
