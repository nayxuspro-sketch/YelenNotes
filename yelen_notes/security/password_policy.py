"""Politique de longueur et de simplicité des mots de passe à l'authentification."""

import re

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128
MAX_PASSWORD_BYTES = 1024
_COMMON_PASSWORDS = {
    "password", "password123", "password1234", "qwerty123456", "qwertyuiop12",
    "123456789012", "1234567890", "azerty123456", "admin12345678", "letmein123456",
    "bienvenue123", "bonjour123456",
}


def password_policy_error(password: str) -> str | None:
    """Retourne un message utilisateur si le mot de passe n'est pas acceptable."""
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Le mot de passe doit comporter au moins {MIN_PASSWORD_LENGTH} caractères."
    if len(password) > MAX_PASSWORD_LENGTH or len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        return f"Le mot de passe ne peut pas dépasser {MAX_PASSWORD_LENGTH} caractères."
    normalized = "".join(char for char in password.casefold() if char.isalnum())
    if normalized in _COMMON_PASSWORDS or len(set(normalized)) <= 2 or re.search(r"(.{1,4})\1{2,}", normalized):
        return "Choisissez un mot de passe moins courant et moins prévisible."
    return None
