---
description: Migrating from Pydantic V1.
---
<!-- Excerpt of docs/migration.md from pydantic/pydantic v2.14.4 (MIT License, (c) Pydantic Services Inc.).
     Trimmed for tests: https://github.com/pydantic/pydantic/blob/v2.14.4/docs/migration.md -->

## Install Pydantic V2

Pydantic V2 is now the current production release of Pydantic.

## Migration guide

### Changes to `pydantic.BaseModel`

Various method names have been changed; all non-deprecated `BaseModel` methods now have names matching either the
format `model_.*` or `__.*pydantic.*__`.

| Pydantic V1 | Pydantic V2  |
| ----------- | ------------ |
| `__fields__` | `model_fields` |
| `copy()` | `model_copy()` |
| `dict()` | `model_dump()` |
| `parse_obj()` | `model_validate()` |

### Changes to validators

#### `@validator` and `@root_validator` are deprecated

* `@validator` has been deprecated, and should be replaced with [`@field_validator`](concepts/validators.md), which provides various new features
    and improvements.
* `@root_validator` has been deprecated, and should be replaced with
[`@model_validator`](api/functional_validators.md#pydantic.functional_validators.model_validator), which also provides new features and improvements.

#### `TypeError` is no longer converted to `ValidationError` in validators

Previously, when raising a `TypeError` within a validator function, that error would be wrapped into a `ValidationError`.

#### `@validate_arguments` has been renamed to `@validate_call`

In Pydantic V2, the `@validate_arguments` decorator has been renamed to `@validate_call`.

### Input types are not preserved

In Pydantic V1 we made great efforts to preserve the types of all field inputs for generic collections.

## Moved in Pydantic V2

| Pydantic V1 | Pydantic V2 |
| --- | --- |
| `pydantic.BaseSettings` | [`pydantic_settings.BaseSettings`](#basesettings-has-moved-to-pydantic-settings) |
| `pydantic.PyObject` | [`pydantic.ImportString`][pydantic.types.ImportString] |

## Deprecated and moved in Pydantic V2

| Pydantic V1 | Pydantic V2 |
| --- | --- |
| `pydantic.tools.parse_obj_as` | `pydantic.deprecated.tools.parse_obj_as` |

## Removed in Pydantic V2

* `pydantic.ConstrainedInt`
* `pydantic.NoneBytes`
    * This was an alias to `None | bytes`.
* `pydantic.create_model_from_namedtuple`
