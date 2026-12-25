from apps.catalog.domain.profile import (
    MAX_DISPLAY_NAME_LENGTH,
    validate_bilingual_text,
    validate_slug,
)


def validate_public_slug(raw) -> str | None:
    try:
        return validate_slug(raw)
    except ValueError:
        return None


def validate_publishable(
    *,
    slug: str,
    display_name,
    active_public_locations_count: int,
    active_public_services_count: int,
) -> list[tuple[str, str]]:
    errors: list[tuple[str, str]] = []
    try:
        validate_slug(slug)
    except ValueError:
        errors.append(("slug", "invalid"))

    try:
        validate_bilingual_text(display_name, required=True, max_length=MAX_DISPLAY_NAME_LENGTH)
    except ValueError as err:
        errors.append(("display_name", str(err)))

    if active_public_locations_count < 1:
        errors.append(("locations", "required"))
    if active_public_services_count < 1:
        errors.append(("services", "required"))

    return errors
