# What counts as a licence text, and which full texts a source file asks for
# by its SPDX identifiers.
import re

# What only the full text of a licence has, by its SPDX identifier without
# "-only", "-or-later" or "+". A build that reads another one stops: add it.
FULL = {
    'Apache-2.0': r'Apache License Version 2\.0, January 2004 .*END OF TERMS AND CONDITIONS',
    'BSD-3-Clause': r'Redistribution and use in source and binary forms.* Neither the name .*ARE DISCLAIMED',
    'BSL-1.0': r'Boost Software License - Version 1\.0 .*THE SOFTWARE IS PROVIDED "AS IS"',
    'GPL-1.0': r'GNU GENERAL PUBLIC LICENSE Version 1, February 1989 .*END OF TERMS AND CONDITIONS',
    'GPL-2.0': r'GNU GENERAL PUBLIC LICENSE Version 2, June 1991 .*END OF TERMS AND CONDITIONS',
    'LGPL-2.1': r'GNU LESSER GENERAL PUBLIC LICENSE Version 2\.1, February 1999 .*END OF TERMS AND CONDITIONS',
    'Linux-syscall-note': r'user programs that use kernel services by normal system calls',
    'MIT': r'Permission is hereby granted, free of charge.*THE SOFTWARE IS PROVIDED "AS IS"',
    'SGI-B-2.0': r'SGI FREE SOFTWARE LICENSE B \(Version 2\.0.*THE SOFTWARE IS PROVIDED "AS IS"',
}
NAME = r'\(*[A-Za-z0-9][\w.+-]*\)*'
EXPRESSION = re.compile(rf'SPDX-License-Identifier:[ \t]*({NAME}(?:(?:[ \t]+(?:AND|OR|WITH)[ \t]+|/){NAME})*)')


def words(path):
    return path.read_text(errors='replace').split()


def is_text(path):
    """Not an empty file, nor one that only points to another, as the
    "../LICENSE" that a symbolic link becomes in some archives."""
    return path.is_file() and len(words(path)) >= 20


def any_text(directory):
    return any(is_text(path) for path in directory.rglob('*'))


def identifiers(source):
    """The licences and exceptions the SPDX lines of a source file name."""
    return {re.sub(r'(-only|-or-later|\+)$', '', name) for expression in EXPRESSION.findall(source)
            for name in re.split(r'[\s()/]+', expression) if name and name not in ('AND', 'OR', 'WITH')}


def without_full_text(names, texts):
    """The identifiers whose full text is in none of these files."""
    texts = [' '.join(words(path)) for path in texts]
    return [name for name in sorted(names)
            if name not in FULL or not any(re.search(FULL[name], text, re.IGNORECASE) for text in texts)]
