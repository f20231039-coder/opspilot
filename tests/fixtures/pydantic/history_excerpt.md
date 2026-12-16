<!-- Excerpt of HISTORY.md from pydantic/pydantic v2.14.4 (MIT License, (c) Pydantic Services Inc.).
     Trimmed for tests: https://github.com/pydantic/pydantic/blob/v2.14.4/HISTORY.md -->

## v2.14.4 (2026-11-19)

* Fix serialization of nested unions by @someone in [#14400](https://github.com/pydantic/pydantic/pull/14400)

## v2.14.0 (2026-10-08)

* Deprecate `pydantic.v1.parse_raw_as` in favour of `TypeAdapter` by @someone in [#13900](https://github.com/pydantic/pydantic/pull/13900)
* Remove support for `eval_type_backport()` by @Viicos in [#13133](https://github.com/pydantic/pydantic/pull/13133)

## v2.14.0b1 (2026-08-06)

* First beta of 2.14

## v2.1.0 (2023-07-25)

* Remove `pydantic.validate_arguments` from the top-level namespace
  (use `pydantic.deprecated.decorator.validate_arguments`) by @someone in [#6000](https://github.com/pydantic/pydantic/pull/6000)

## v2.0 (2023-06-30)

[GitHub release](https://github.com/pydantic/pydantic/releases/tag/v2.0)

Pydantic V2 is here! :tada:

## v2.0b3 (2023-06-16)

Third beta pre-release of Pydantic V2

## v1.10.2 (2022-09-05)

* **Revert Breaking Change**: _v1.10.1_ removed `__parameters__` from `BaseModel`

## v1.10.0 (2022-08-30)

* Deprecate `Config.fields` in favour of `Field` by @someone in [#4000](https://github.com/pydantic/pydantic/pull/4000)
