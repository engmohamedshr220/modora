CHOICES = {
    "default_locale": ("ar", "en"),
    "currency": ("EGP", "SAR", "AED", "USD"),
    "time_zone": ("Africa/Cairo", "Asia/Riyadh", "Asia/Dubai", "Etc/UTC"),
}


def validate_settings(values):
    return [
        (field, "invalid")
        for field, choices in CHOICES.items()
        if field in values and (not isinstance(values[field], str) or values[field] not in choices)
    ]
