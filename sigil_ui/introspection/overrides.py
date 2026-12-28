"""Hand written UI hints, layered over what introspection discovers.

Introspection finds *which* properties exist (so new sigil fields or argparse
parameters show up automatically); this file only improves *how* they look.
Anything not listed here still gets a sensible generic widget.
"""

from typing import Any

# keys handled by dedicated UI (tree edges, argument editor, ...) or internal
HIDDEN_COMMAND_FIELDS = {
    'subparsers',
    'parents',
    'inherited',
    'parser_kwargs',
    'args',
    'parent',
}
HIDDEN_ARGUMENT_FIELDS = {'kw'}
HIDDEN_GROUP_FIELDS = {'args', 'mutex', 'kw'}
# argparse plumbing that sigil fills in itself
HIDDEN_PARSER_PARAMS = {'prog', 'parents', 'formatter_class'}
HIDDEN_ACTION_PARAMS = {'option_strings'}

_TEXT = {'widget': 'text'}
COMMON_WIDGETS: dict[str, dict[str, Any]] = {
    'help': {'widget': 'textarea'},
    'description': {'widget': 'textarea'},
    'epilog': {'widget': 'textarea'},
    **{key: _TEXT for key in (
        'dest', 'metavar', 'usage', 'title', 'version',
        'prefix_chars', 'fromfile_prefix_chars', 'conflict_handler',
    )},
}
COMMAND_WIDGETS: dict[str, dict[str, Any]] = {
    'name': _TEXT,
    'script': {'widget': 'combo', 'options_source': 'scripts'},
    'inherit': {'widget': 'dependency-picks'},
}
ARGUMENT_WIDGETS: dict[str, dict[str, Any]] = {
    'name': {'widget': 'stringlist'},
    'nargs': {'widget': 'combo', 'options': ['?', '*', '+', '...']},
    'type': {'widget': 'select'},
    'default': {'widget': 'any'},
    'const': {'widget': 'any'},
    'choices': {'widget': 'any'},
}

DESCRIPTIONS: dict[str, str] = {
    'name': 'Flags like -p / --port, or a bare name for a positional argument.',
    'help': 'Shown in --help output.',
    'script': 'Module (without .py) inside the script directory that runs this command.',
    'script_dir': 'Where scripts live; inherited by subcommands.',
    'known_args': 'Use parse_known_args and collect leftovers in ctx["other_args"].',
    'default': 'Used when no subcommand is given / the value when the flag is absent.',
    'load': 'Disable to detach this command (and its subtree) without deleting it.',
    'requirements': 'pip requirements this command needs.',
    'inherit': 'Root arguments (and scripts) of other sigils to reuse. Must be in depends.',
    'dest': 'Attribute name on the parsed namespace.',
    'action': 'What argparse does with the value.',
    'nargs': 'How many values are consumed.',
    'type': 'Python builtin the value is converted with.',
    'choices': 'Restrict values to this list.',
    'required': 'Fail when the argument is missing.',
    'metavar': 'Placeholder used in usage text.',
    'const': 'Constant used by store_const / append_const / optional nargs.',
    'aliases': 'Alternative names for this subcommand.',
    'add_help': 'Add the automatic -h/--help flag. Sigils that are inherited need this off.',
    'usage': 'Override the generated usage line.',
}

# shown without expanding "advanced"
COMMON_PARSER_PARAMS = {'description', 'aliases', 'add_help'}
COMMON_ACTION_PARAMS = {
    'action',
    'type',
    'default',
    'nargs',
    'choices',
    'required',
}
