"""Service de gestion des élèves, renumérotation et passage d'une année à l'autre (§7 CdC)."""

from __future__ import annotations

from datetime import date

from yelen_notes.extensions import db
from yelen_notes.models import AcademicClass, ClassEnrollment, Student, utcnow_naive
from yelen_notes.services.student_status_service import replace_enrollment_student_statuses


_UNSET = object()


class StudentValidationError(ValueError):
    """Erreur fonctionnelle lors de la création ou modification d'une fiche élève."""


def normalize_last_name(raw: str) -> str:
    return " ".join((raw or "").strip().split()).upper()


def normalize_first_names(raw: str) -> str:
    parts = (raw or "").strip().split()
    return " ".join(p[:1].upper() + p[1:] if p else "" for p in parts)


def generate_student_code(reference_year: int | None = None) -> str:
    """Generate a compact yearly matricule such as ``E26-001`` for new records."""
    year_num = reference_year or date.today().year
    prefix = f"E{year_num % 100:02d}-"
    existing_codes = Student.query.with_entities(Student.unique_code).filter(
        Student.unique_code.like(f"{prefix}%")
    )
    highest_sequence = 0
    for (existing_code,) in existing_codes:
        suffix = existing_code[len(prefix) :]
        if suffix.isdigit():
            highest_sequence = max(highest_sequence, int(suffix))

    next_sequence = highest_sequence + 1
    while True:
        # Three digits keep ordinary matricules short; the field expands safely above 999.
        code = f"{prefix}{next_sequence:03d}"
        if not Student.query.filter_by(unique_code=code).first():
            return code
        next_sequence += 1


def next_roll_number(class_id: int) -> int:
    max_roll = (
        db.session.query(db.func.max(ClassEnrollment.roll_number))
        .filter(ClassEnrollment.class_id == class_id)
        .scalar()
    )
    return (int(max_roll) + 1) if max_roll else 1


def validate_student_birth_date(birth_date: date, ref_date: date) -> int:
    """Vérifie la cohérence de la date de naissance et retourne l'âge exact à `ref_date`."""
    if birth_date >= ref_date:
        raise StudentValidationError(
            "La date de naissance doit être antérieure à la date de référence de l'année scolaire."
        )
    before_bday = (ref_date.month, ref_date.day) < (birth_date.month, birth_date.day)
    age = ref_date.year - birth_date.year - (1 if before_bday else 0)
    if age < 2 or age > 30:
        raise StudentValidationError(
            f"Date de naissance incohérente pour le primaire (âge calculé : {age} ans)."
        )
    return age


def update_student_record(
    *,
    student: Student,
    last_name: str,
    first_names: str,
    sex: str,
    birth_date: date,
    birth_place: str | None | object = _UNSET,
    father_name: str | None | object = _UNSET,
    mother_name: str | None | object = _UNSET,
    emergency_contact_name: str | None | object = _UNSET,
    emergency_contact_phone: str | None | object = _UNSET,
    commit: bool = True,
) -> dict[str, dict[str, str]]:
    """Met à jour l'identité permanente de l'élève sans modifier ses inscriptions."""
    clean_last = normalize_last_name(last_name)
    clean_first = normalize_first_names(first_names)
    clean_sex = (sex or "").strip().upper()
    if not clean_last or not clean_first:
        raise StudentValidationError("Le nom et les prénoms de l'élève sont obligatoires.")
    if clean_sex not in ("M", "F"):
        raise StudentValidationError("Le sexe de l'élève doit être 'M' ou 'F'.")
    validate_student_birth_date(birth_date, date.today())

    def optional_value(raw: str | None | object, old: str | None, max_length: int) -> str | None:
        if raw is _UNSET:
            return old
        return (str(raw or "").strip()[:max_length] or None)

    values = {
        "last_name": clean_last,
        "first_names": clean_first,
        "sex": clean_sex,
        "birth_date": birth_date,
        "birth_place": optional_value(birth_place, student.birth_place, 120),
        "father_name": optional_value(father_name, student.father_name, 150),
        "mother_name": optional_value(mother_name, student.mother_name, 150),
        "emergency_contact_name": (
            student.emergency_contact_name if emergency_contact_name is _UNSET
            else (" ".join(str(emergency_contact_name or "").split())[:150] or None)
        ),
        "emergency_contact_phone": optional_value(emergency_contact_phone, student.emergency_contact_phone, 40),
    }
    changes = {}
    for field, new_value in values.items():
        old_value = getattr(student, field)
        if old_value != new_value:
            changes[field] = {"old": str(old_value or ""), "new": str(new_value or "")}
            setattr(student, field, new_value)
    if changes:
        student.updated_at = utcnow_naive()
    if commit:
        db.session.commit()
    return changes


def register_student_record(
    *,
    establishment_id: int,
    last_name: str,
    first_names: str,
    sex: str,
    birth_date: date,
    birth_place: str | None = None,
    father_name: str | None = None,
    mother_name: str | None = None,
    emergency_contact_name: str | None = None,
    emergency_contact_phone: str | None = None,
    commit: bool = True,
) -> Student:
    """Enregistre l'identité permanente d'un élève sans créer d'inscription de classe."""
    clean_last = normalize_last_name(last_name)
    clean_first = normalize_first_names(first_names)
    clean_sex = (sex or "").strip().upper()
    if not clean_last or not clean_first:
        raise StudentValidationError("Le nom et les prénoms de l'élève sont obligatoires.")
    if clean_sex not in ("M", "F"):
        raise StudentValidationError("Le sexe de l'élève doit être 'M' ou 'F'.")
    validate_student_birth_date(birth_date, date.today())

    identity_establishment_id = establishment_id or 1
    establishment_filter = (
        (Student.establishment_id == identity_establishment_id) | Student.establishment_id.is_(None)
        if identity_establishment_id == 1
        else Student.establishment_id == identity_establishment_id
    )
    same_identity = Student.query.filter(
        establishment_filter,
        Student.last_name == clean_last,
        db.func.lower(Student.first_names) == clean_first.lower(),
        Student.birth_date == birth_date,
    ).first()
    if same_identity is not None:
        raise StudentValidationError(
            f"Un dossier similaire existe déjà sous le matricule {same_identity.unique_code}. "
            "Vérifiez l’identité et réutilisez ce matricule pour une inscription."
        )

    student = Student(
        establishment_id=establishment_id or 1,
        unique_code=generate_student_code(),
        last_name=clean_last,
        first_names=clean_first,
        sex=clean_sex,
        birth_date=birth_date,
        birth_place=(birth_place or "").strip()[:120] or None,
        father_name=(father_name or "").strip()[:150] or None,
        mother_name=(mother_name or "").strip()[:150] or None,
        emergency_contact_name=" ".join((emergency_contact_name or "").split())[:150] or None,
        emergency_contact_phone=(emergency_contact_phone or "").strip()[:40] or None,
    )
    db.session.add(student)
    if commit:
        db.session.commit()
    return student


def enroll_registered_student(
    *,
    student: Student,
    academic_class: AcademicClass,
    roll_number: int | None = None,
    schooling_status: str | None = None,
    repeated_class_detail: str | None = None,
    observations: str | None = None,
    is_active: bool = True,
    commit: bool = True,
) -> ClassEnrollment:
    """Inscrit un dossier existant par matricule dans une seule classe de l'année choisie."""
    if academic_class.school_year.is_closed:
        raise StudentValidationError("Impossible d'inscrire un élève dans une année scolaire clôturée.")
    class_establishment_id = academic_class.establishment_id or academic_class.school_year.establishment_id or 1
    if (student.establishment_id or 1) != class_establishment_id:
        raise StudentValidationError("Ce matricule appartient à un autre établissement.")
    validate_student_birth_date(student.birth_date, academic_class.school_year.age_reference_date)

    existing = ClassEnrollment.query.filter_by(
        student_id=student.id,
        school_year_id=academic_class.school_year_id,
    ).first()
    if existing is not None:
        raise StudentValidationError(
            f"L'élève {student.full_name} ({student.unique_code}) est déjà inscrit(e) en "
            f"{existing.academic_class.name} pour l'année {academic_class.school_year.label}."
        )

    assigned_roll = roll_number if roll_number is not None else next_roll_number(academic_class.id)
    if assigned_roll <= 0:
        raise StudentValidationError("Le numéro d'ordre doit être strictement positif.")
    duplicate_roll = ClassEnrollment.query.filter_by(
        class_id=academic_class.id,
        roll_number=assigned_roll,
    ).first()
    if duplicate_roll is not None:
        raise StudentValidationError(f"Le numéro d'ordre {assigned_roll} est déjà utilisé dans {academic_class.name}.")

    enrollment = ClassEnrollment(
        student_id=student.id,
        class_id=academic_class.id,
        school_year_id=academic_class.school_year_id,
        roll_number=assigned_roll,
        schooling_status=(schooling_status or "").strip()[:120] or None,
        repeated_class_detail=(repeated_class_detail or "").strip()[:150] or None,
        observations=(observations or "").strip() or None,
        is_active=is_active,
    )
    db.session.add(enrollment)
    if commit:
        db.session.commit()
    return enrollment


def create_and_enroll_student(
    *,
    academic_class: AcademicClass,
    last_name: str,
    first_names: str,
    sex: str,
    birth_date: date,
    birth_place: str | None = None,
    father_name: str | None = None,
    mother_name: str | None = None,
    emergency_contact_name: str | None = None,
    emergency_contact_phone: str | None = None,
    roll_number: int | None = None,
    unique_code: str | None = None,
    schooling_status: str | None = None,
    repeated_class_detail: str | None = None,
    observations: str | None = None,
    is_active: bool = True,
    commit: bool = True,
) -> ClassEnrollment:
    """Crée une identité élève (ou rattache si matricule fourni) et l'inscrit dans la classe."""
    clean_last = normalize_last_name(last_name)
    clean_first = normalize_first_names(first_names)
    clean_sex = (sex or "").strip().upper()
    clean_birth_place = (birth_place or "").strip()[:120] or None
    clean_father_name = (father_name or "").strip()[:150] or None
    clean_mother_name = (mother_name or "").strip()[:150] or None
    clean_emergency_contact_name = " ".join((emergency_contact_name or "").split())[:150] or None
    clean_emergency_contact_phone = (emergency_contact_phone or "").strip()[:40] or None

    if not clean_last or not clean_first:
        raise StudentValidationError("Le nom et les prénoms de l'élève sont obligatoires.")
    if clean_sex not in ("M", "F"):
        raise StudentValidationError("Le sexe de l'élève doit être 'M' ou 'F'.")

    validate_student_birth_date(birth_date, academic_class.school_year.age_reference_date)

    # Contrôle anti-doublon dans la même classe
    existing_in_class = (
        ClassEnrollment.query.join(Student)
        .filter(
            ClassEnrollment.class_id == academic_class.id,
            Student.last_name == clean_last,
            db.func.lower(Student.first_names) == clean_first.lower(),
            Student.birth_date == birth_date,
        )
        .first()
    )
    if existing_in_class is not None:
        raise StudentValidationError(
            f"Doublon détecté : l'élève {clean_last} {clean_first} né(e) le "
            f"{birth_date.strftime('%d/%m/%Y')} est déjà inscrit(e) dans {academic_class.name} (N° {existing_in_class.roll_number})."
        )

    student = None
    if unique_code and unique_code.strip():
        student = Student.query.filter_by(unique_code=unique_code.strip()).first()

    if student is None:
        code = (unique_code or "").strip() or generate_student_code(
            academic_class.school_year.age_reference_date.year
        )
        student = Student(
            establishment_id=academic_class.establishment_id or academic_class.school_year.establishment_id or 1,
            unique_code=code,
            last_name=clean_last,
            first_names=clean_first,
            sex=clean_sex,
            birth_date=birth_date,
            birth_place=clean_birth_place,
            father_name=clean_father_name,
            mother_name=clean_mother_name,
            emergency_contact_name=clean_emergency_contact_name,
            emergency_contact_phone=clean_emergency_contact_phone,
        )
        db.session.add(student)
        db.session.flush()
    else:
        already_same_year = ClassEnrollment.query.filter_by(
            student_id=student.id,
            school_year_id=academic_class.school_year_id,
        ).first()
        if already_same_year is not None:
            raise StudentValidationError(
                f"Cet élève ({student.unique_code}) est déjà inscrit dans la classe "
                f"{already_same_year.academic_class.name} pour cette année scolaire."
            )
        # Lors d'une réinscription par matricule, les valeurs vides ne remplacent pas le dossier permanent.
        if clean_birth_place:
            student.birth_place = clean_birth_place
        if clean_father_name:
            student.father_name = clean_father_name
        if clean_mother_name:
            student.mother_name = clean_mother_name
        if clean_emergency_contact_name:
            student.emergency_contact_name = clean_emergency_contact_name
        if clean_emergency_contact_phone:
            student.emergency_contact_phone = clean_emergency_contact_phone

    assigned_roll = roll_number if (roll_number and roll_number > 0) else next_roll_number(academic_class.id)
    enrollment = ClassEnrollment(
        student_id=student.id,
        class_id=academic_class.id,
        school_year_id=academic_class.school_year_id,
        roll_number=assigned_roll,
        schooling_status=(schooling_status or "").strip()[:120] or None,
        repeated_class_detail=(repeated_class_detail or "").strip()[:150] or None,
        observations=(observations or "").strip() or None,
        is_active=is_active,
    )
    db.session.add(enrollment)
    if commit:
        db.session.commit()
    return enrollment


def update_student_and_enrollment(
    *,
    enrollment: ClassEnrollment,
    last_name: str,
    first_names: str,
    sex: str,
    birth_date: date,
    birth_place: str | None | object = _UNSET,
    father_name: str | None | object = _UNSET,
    mother_name: str | None | object = _UNSET,
    emergency_contact_name: str | None | object = _UNSET,
    emergency_contact_phone: str | None | object = _UNSET,
    roll_number: int | None = None,
    unique_code: str | None = None,
    schooling_status: str | None = None,
    repeated_class_detail: str | None = None,
    observations: str | None = None,
    commit: bool = True,
) -> dict[str, dict[str, str]]:
    """Met à jour l'identité (`Student`) et les informations scolaires (`ClassEnrollment`) d'un élève.

    Retourne le dictionnaire des champs effectivement modifiés (`{"champ": {"old": ..., "new": ...}}`).
    """
    ac = enrollment.academic_class
    student = enrollment.student

    clean_last = normalize_last_name(last_name)
    clean_first = normalize_first_names(first_names)
    clean_sex = (sex or "").strip().upper()
    clean_code = (unique_code or "").strip()[:40] if unique_code is not None else student.unique_code
    if not clean_code:
        clean_code = student.unique_code

    if not clean_last or not clean_first:
        raise StudentValidationError("Le nom et les prénoms de l'élève sont obligatoires.")
    if clean_sex not in ("M", "F"):
        raise StudentValidationError("Le sexe de l'élève doit être 'M' ou 'F'.")

    validate_student_birth_date(birth_date, ac.school_year.age_reference_date)

    if clean_code != student.unique_code:
        existing_code = Student.query.filter(
            Student.unique_code == clean_code,
            Student.id != student.id,
        ).first()
        if existing_code is not None:
            raise StudentValidationError(
                f"Le matricule « {clean_code} » est déjà attribué à l'élève {existing_code.full_name}."
            )

    duplicate_in_class = (
        ClassEnrollment.query.join(Student)
        .filter(
            ClassEnrollment.class_id == ac.id,
            ClassEnrollment.id != enrollment.id,
            Student.last_name == clean_last,
            db.func.lower(Student.first_names) == clean_first.lower(),
            Student.birth_date == birth_date,
        )
        .first()
    )
    if duplicate_in_class is not None:
        raise StudentValidationError(
            f"Doublon détecté : l'élève {clean_last} {clean_first} né(e) le "
            f"{birth_date.strftime('%d/%m/%Y')} figure déjà dans {ac.name} (N° {duplicate_in_class.roll_number})."
        )

    new_roll = roll_number if (roll_number is not None and roll_number > 0) else enrollment.roll_number
    new_schooling = (schooling_status or "").strip()[:120] or None
    new_repeated = (repeated_class_detail or "").strip()[:150] or None
    new_obs = (observations or "").strip() or None
    new_birth_place = (
        student.birth_place if birth_place is _UNSET else (str(birth_place or "").strip()[:120] or None)
    )
    new_father_name = (
        student.father_name if father_name is _UNSET else (str(father_name or "").strip()[:150] or None)
    )
    new_mother_name = (
        student.mother_name if mother_name is _UNSET else (str(mother_name or "").strip()[:150] or None)
    )
    new_emergency_contact_name = (
        student.emergency_contact_name if emergency_contact_name is _UNSET
        else (" ".join(str(emergency_contact_name or "").split())[:150] or None)
    )
    new_emergency_contact_phone = (
        student.emergency_contact_phone if emergency_contact_phone is _UNSET
        else (str(emergency_contact_phone or "").strip()[:40] or None)
    )

    changes: dict[str, dict[str, str]] = {}

    def _track(field_label: str, old_val: object, new_val: object) -> None:
        old_str = "" if old_val is None else str(old_val)
        new_str = "" if new_val is None else str(new_val)
        if old_str != new_str:
            changes[field_label] = {"old": old_str, "new": new_str}

    _track("unique_code", student.unique_code, clean_code)
    _track("last_name", student.last_name, clean_last)
    _track("first_names", student.first_names, clean_first)
    _track("sex", student.sex, clean_sex)
    _track("birth_date", student.birth_date.isoformat(), birth_date.isoformat())
    _track("birth_place", student.birth_place, new_birth_place)
    _track("father_name", student.father_name, new_father_name)
    _track("mother_name", student.mother_name, new_mother_name)
    _track("emergency_contact_name", student.emergency_contact_name, new_emergency_contact_name)
    _track("emergency_contact_phone", student.emergency_contact_phone, new_emergency_contact_phone)
    _track("roll_number", enrollment.roll_number, new_roll)
    _track("schooling_status", enrollment.schooling_status, new_schooling)
    _track("repeated_class_detail", enrollment.repeated_class_detail, new_repeated)
    _track("observations", enrollment.observations, new_obs)

    if changes:
        student.unique_code = clean_code
        student.last_name = clean_last
        student.first_names = clean_first
        student.sex = clean_sex
        student.birth_date = birth_date
        student.birth_place = new_birth_place
        student.father_name = new_father_name
        student.mother_name = new_mother_name
        student.emergency_contact_name = new_emergency_contact_name
        student.emergency_contact_phone = new_emergency_contact_phone
        student.updated_at = utcnow_naive()

        enrollment.roll_number = new_roll
        enrollment.schooling_status = new_schooling
        enrollment.repeated_class_detail = new_repeated
        enrollment.observations = new_obs
        enrollment.updated_at = utcnow_naive()

    if commit:
        db.session.commit()
    return changes


def renumber_class_alphabetically(academic_class: AcademicClass, commit: bool = True) -> int:
    """Renumérote de 1 à N par ordre alphabétique (actifs d'abord, puis inactifs conservés)."""
    enrollments = (
        ClassEnrollment.query.join(Student)
        .filter(ClassEnrollment.class_id == academic_class.id)
        .all()
    )
    sorted_enrollments = sorted(
        enrollments,
        key=lambda e: (
            0 if e.is_active else 1,
            e.student.last_name,
            e.student.first_names,
            e.student.birth_date,
        ),
    )
    for idx, enrollment in enumerate(sorted_enrollments, start=1):
        enrollment.roll_number = idx
        enrollment.updated_at = utcnow_naive()
    if commit:
        db.session.commit()
    return len(sorted_enrollments)


def toggle_enrollment_active_state(
    enrollment: ClassEnrollment,
    is_active: bool,
    reason: str | None = None,
    commit: bool = True,
) -> ClassEnrollment:
    """Active ou désactive un élève sans jamais supprimer ses notes ni son historique (§7.1 CdC)."""
    enrollment.is_active = is_active
    if not is_active:
        enrollment.deactivated_at = utcnow_naive()
        enrollment.deactivation_reason = (reason or "").strip()[:200] or "Désactivé en cours d'année"
    else:
        enrollment.deactivated_at = None
        enrollment.deactivation_reason = None
    enrollment.updated_at = utcnow_naive()
    if commit:
        db.session.commit()
    return enrollment


def promote_or_repeat_students(
    *,
    source_class: AcademicClass,
    target_class: AcademicClass,
    decisions_by_enrollment_id: dict[int, str],
    renumber_target: bool = True,
    commit: bool = True,
) -> dict[str, int]:
    """Transfère les élèves sélectionnés d'une année scolaire vers une classe de l'année suivante (§7.1 CdC).

    `decisions_by_enrollment_id` associe `enrollment.id` -> `'ADMIS'` | `'REDOUBLE'` | `'SORTI'`.
    Seuls `'ADMIS'` et `'REDOUBLE'` créent une inscription dans `target_class`.
    """
    if source_class.school_year_id == target_class.school_year_id:
        raise StudentValidationError(
            "Le passage annuel ou redoublement doit cibler une classe d'une autre année scolaire."
        )

    counts = {"enrolled": 0, "skipped_existing": 0, "marked_left": 0}
    current_roll = next_roll_number(target_class.id)

    for enr_id, decision in decisions_by_enrollment_id.items():
        enrollment = db.session.get(ClassEnrollment, enr_id)
        if enrollment is None or enrollment.class_id != source_class.id:
            continue

        clean_dec = (decision or "").strip().upper()
        if clean_dec not in ("ADMIS", "REDOUBLE", "SORTI", "IGNORES"):
            continue
        if clean_dec == "IGNORES":
            continue

        enrollment.annual_decision = clean_dec
        if clean_dec == "SORTI":
            counts["marked_left"] += 1
            continue

        # Vérifier si déjà inscrit dans l'année cible
        already = ClassEnrollment.query.filter_by(
            student_id=enrollment.student_id,
            school_year_id=target_class.school_year_id,
        ).first()
        if already is not None:
            counts["skipped_existing"] += 1
            continue

        inherited_statuses = list(enrollment.student_statuses)
        if not inherited_statuses:
            raise StudentValidationError(
                f"Attribuez au moins un statut à {enrollment.student.full_name} avant son passage d'année."
            )
        target_establishment_id = target_class.establishment_id or target_class.school_year.establishment_id or 1
        if any(status.establishment_id != target_establishment_id for status in inherited_statuses):
            raise StudentValidationError(
                "Les statuts de l'inscription d'origine ne correspondent pas à l'établissement de la classe cible."
            )

        repeated_info = enrollment.repeated_class_detail
        if clean_dec == "REDOUBLE":
            tag = f"{source_class.name} ({source_class.school_year.label})"
            repeated_info = f"{repeated_info} ; {tag}" if repeated_info else tag

        new_enr = ClassEnrollment(
            student_id=enrollment.student_id,
            class_id=target_class.id,
            school_year_id=target_class.school_year_id,
            roll_number=current_roll,
            schooling_status=enrollment.schooling_status,
            repeated_class_detail=repeated_info,
            observations=None,
            is_active=True,
        )
        current_roll += 1
        db.session.add(new_enr)
        db.session.flush()
        replace_enrollment_student_statuses(new_enr.id, inherited_statuses)
        counts["enrolled"] += 1

    db.session.flush()
    if renumber_target and counts["enrolled"] > 0:
        renumber_class_alphabetically(target_class, commit=False)
    if commit:
        db.session.commit()
    return counts
