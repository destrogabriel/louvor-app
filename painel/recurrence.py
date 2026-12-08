"""Date calculations for independent event drafts, without Django dependencies."""
import calendar
from datetime import UTC, datetime, timedelta

MAX_OCCURRENCES = 24
FREQUENCIES = ("weekly", "fortnight", "monthly")


def month_date(anchor, offset):
    """Use the original day each month, clamping to the last day if needed."""
    year, month0 = divmod(anchor.year * 12 + anchor.month - 1 + offset, 12)
    month = month0 + 1
    day = min(anchor.day, calendar.monthrange(year, month)[1])
    return anchor.replace(year=year, month=month, day=day)


def local_datetime(day, local_time, tz):
    """Reject non-existent or ambiguous local wall times rather than guessing."""
    naive = datetime.combine(day, local_time.replace(tzinfo=None))
    instants = {}
    for fold in (0, 1):
        candidate = naive.replace(tzinfo=tz, fold=fold)
        instant = candidate.astimezone(UTC)
        if instant.astimezone(tz).replace(tzinfo=None) == naive:
            instants[instant] = candidate
    if len(instants) != 1:
        raise ValueError("Existe um horário inexistente ou ambíguo em uma das datas. Escolha outro horário.")
    return next(iter(instants.values()))


def build_occurrences(start_at, end_at, frequency, count, tz):
    if frequency not in FREQUENCIES or not 2 <= count <= MAX_OCCURRENCES:
        raise ValueError("Informe uma frequência válida e uma quantidade entre 2 e 24.")
    if start_at.utcoffset() is None or end_at.utcoffset() is None:
        raise ValueError("Os horários precisam ter um fuso horário definido.")
    if end_at.astimezone(UTC) <= start_at.astimezone(UTC):
        raise ValueError("O término deve ser posterior ao início.")
    start = start_at.astimezone(tz)
    end = end_at.astimezone(tz)
    day_offset = (end.date() - start.date()).days
    result = []
    try:
        for i in range(count):
            if frequency == "monthly":
                day = month_date(start.date(), i)
            else:
                step = 7 if frequency == "weekly" else 14
                day = start.date() + timedelta(days=i * step)
            first = local_datetime(day, start.time(), tz)
            last = local_datetime(day + timedelta(days=day_offset), end.time(), tz)
            first_utc = first.astimezone(UTC)
            last_utc = last.astimezone(UTC)
            if last_utc <= first_utc:
                raise ValueError("O término de uma ocorrência não é posterior ao início.")
            if result and first_utc < result[-1][1].astimezone(UTC):
                raise ValueError("As ocorrências ficariam sobrepostas. Reduza a duração ou altere a frequência.")
            result.append((first, last))
    except OverflowError as exc:
        raise ValueError("As datas ultrapassam o intervalo permitido.") from exc
    return result
