"""Импорт прайс-листа из CSV (Celery).

См. ARCHITECTURE_PLAN.md §7 (пайплайн), §16 п.3 (override_price — сохранение),
§17.2 (курс прайса, MANUAL на MVP).

Контракт:
  Вход:  ``version_id`` — ``PriceListVersion`` в статусе ``QUEUED``, файл уже в
         S3 ``tmp-uploads/{version_id}/{filename}``.
  Шаги:
    1. скачать CSV из S3 (transient-сбой хранилища → ограниченный ретрай);
    2. сполить во временный файл, сопоставление колонок (§7.1);
    3. нормализация батча, upsert батчами по ``BATCH_SIZE``: товары + запись
       PriceHistory, конвертация цены в BYN по ``rate_to_byn``; при DB-ошибке
       батча строки идут в отчёт. Файл читается батчами: в памяти держится
       ~одна копия файла, а не весь DataFrame + все нормализованные строки;
    4. ``ARCHIVE_MISSING``/``REPLACE`` → soft-delete отсутствующих;
    5. ``status=DONE``, счётчики ``rows_ok/rows_error``;
    6. ошибки → CSV-отчёт в S3 ``error-logs/`` (ключ в ``error_log_key``).

Идемпотентность: задача стартует только при ``status=QUEUED`` (иначе no-op);
слепой авто-ретрай отключён (``autoretry_for=()``) — критическая ошибка фиксирует
``status=FAILED`` и пишется в лог, без риска двойного прогона. Единственное
исключение — transient-сбой S3 (``TransientImportError``): ограниченный ретрай
(3 попытки, экспоненциальный backoff 30/60/120 с) с ресетом PROCESSING→QUEUED
перед повторной доставкой; после исчерпания ретраев версия фиксируется как
FAILED (DLQ в БД, ``_mark_failed``). Ошибки БД сознательно НЕ ретраятся: батчи
upsert/PriceHistory уже закоммичены, повторный запуск импорта прошёл бы заново
и задублировал записи.
"""
from __future__ import annotations

import asyncio
import csv
import io
import os
import tempfile
import uuid
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

import polars as pl
from sqlalchemy import select

from app.core.config import settings
from app.core.logging import get_logger
from app.core.sanitize import spreadsheet_cell
from app.importers.csv_price import (
    NormalizedRow,
    RowError,
    SchemaError,
    detect_separator,
    normalize_row,
    resolve_columns,
    sku_of_row,
)
from app.models.catalog import Brand, PriceListVersion, Series
from app.models.enums import ImportMode, PriceListVersionStatus
from app.repositories.catalog import (
    add_price_history,
    archive_missing,
    get_or_create_brand,
    get_or_create_series,
    upsert_product,
)
from app.repositories.notifications import create_notification
from app.services import storage
from app.services.cache import CATALOG_TAG, FILTERS_TAG, invalidate_tags
from app.services.notification_events import notification_payload, publish_notification
from app.services.notifications import build_import_done_text, build_import_failed_text
from app.tasks._common import create_worker_db
from app.workers import celery_app

log = get_logger("app.tasks.import_price_list")

BATCH_SIZE = 2000
TWO_PLACES = Decimal("0.01")

# База экспоненциального backoff ретраев transient-сбоя (30/60/120 с).
RETRY_BACKOFF_BASE = 30


class TransientImportError(Exception):
    """Временный сбой внешней зависимости (S3) — задача подлежит повтору.

    Ретраятся ТОЛЬКО transient-сбои хранилища. Ошибки БД (OperationalError и
    пр.) сознательно не ретраятся: батчи upsert/PriceHistory уже закоммичены,
    а повторный запуск импорта прошёл бы заново и задублировал записи.
    """


# Отдельный движок для Celery-задач: NullPool (зачем — см. tasks/_common.py).
# Тесты подменяют ``_worker_session`` на свой sessionmaker (тестовый движок).
_worker_engine, _worker_session = create_worker_db()


@celery_app.task(
    bind=True,
    name="import_price_list",
    autoretry_for=(),
    max_retries=3,  # явный лимит ретраев transient-сбоя, не из глобального конфига
)
def run_import(self, version_id: str) -> dict:
    """Запуск импорта. Оборачивает async-пайплайн; ловит критические ошибки.

    Transient-сбой хранилища → ограниченный ретрай (с ресетом
    PROCESSING→QUEUED, см. ``_reset_for_retry``); после исчерпания ретраев —
    FAILED (DLQ в БД). Прочие критические ошибки → FAILED сразу, без ретрая.

    Returns: ``{"version_id", "rows_ok", "rows_error", "rows_total", "status"}``.
    """
    vid = uuid.UUID(version_id)
    try:
        return asyncio.run(_run_import(vid))
    except TransientImportError as exc:
        if self.request.retries < self.max_retries:
            log.warning(
                "import.retry_scheduled",
                version_id=str(vid),
                retries=self.request.retries,
                error=str(exc),
            )
            asyncio.run(_reset_for_retry(vid))
            raise self.retry(
                exc=exc, countdown=RETRY_BACKOFF_BASE * (2 ** self.request.retries)
            ) from exc
        # Ретраи исчерпаны: вместо вечной PROCESSING фиксируем FAILED (DLQ в БД).
        log.exception("import.retries_exhausted", version_id=str(vid), error=str(exc))
        asyncio.run(_mark_failed(vid, str(exc)))
        return {"version_id": str(vid), "status": "FAILED", "error": str(exc)}
    except Exception as exc:  # критическая ошибка → FAILED, без слепого ретрая
        log.exception("import.crashed", version_id=str(vid), error=str(exc))
        asyncio.run(_mark_failed(vid, str(exc)))
        return {"version_id": str(vid), "status": "FAILED", "error": str(exc)}


# ----------------------------- async pipeline -----------------------------

async def _run_import(version_id: uuid.UUID) -> dict:
    async with _worker_session() as db:
        version = await _lock_version(db, version_id)
        if version is None:
            # Уже обработана (не QUEUED) — идемпотентный no-op.
            log.info("import.skipped_not_queued", version_id=str(version_id))
            return {"version_id": str(version_id), "status": "skipped"}

        try:
            rows_ok, rows_error, rows_total = await _process(db, version)
            # Триггер уведомлений об изменении цен (§20.4, §7.2 шаг 8).
            # Lazy-import: notifications тянет много зависимостей, избегаем
            # цикличности на верхнем уровне модуля.
            from app.tasks.notifications import dispatch_price_changed

            try:
                dispatch_price_changed.delay(str(version_id))
            except Exception as exc:
                # Импорт уже зафиксирован как DONE. Не откатываем его из-за
                # недоступного брокера, но оставляем явный сигнал для алерта и
                # ручной повторной постановки уведомления.
                log.exception(
                    "import.price_notification_dispatch_failed",
                    version_id=str(version_id),
                    error=str(exc),
                )
        except SchemaError as exc:
            # Файл целиком непригоден: версия DONE с одной ошибкой схемы.
            await _finalize(db, version, ok=0, err=1, total=0,
                            errors=[RowError(1, "_schema", str(exc))])
            log.warning("import.schema_error", version_id=str(version_id), error=str(exc))
            return {"version_id": str(version_id), "status": version.status,
                    "rows_ok": 0, "rows_error": 1, "rows_total": 0}
        # TransientImportError / ObjectNotFound / прочее — пробрасываем:
        # transient → ретрай в run_import, остальное → FAILED.

        return {
            "version_id": str(version_id),
            "status": version.status,
            "rows_ok": rows_ok,
            "rows_error": rows_error,
            "rows_total": rows_total,
        }


async def _process(db, version: PriceListVersion) -> tuple[int, int, int]:
    """Скачать → читать батчами (нормализация + upsert) → архивация → финал.

    В памяти держится ~одна копия файла: батчевый reader отдаёт порции строк,
    каждая порция нормализуется и сразу пишется в БД, а не накапливается
    целиком (как было: весь DataFrame + все нормализованные строки).
    """
    s3_key = f"{version.id}/{version.filename}"
    try:
        data = storage.get_bytes(settings.s3_bucket_tmp, s3_key)
    except storage.ObjectNotFound:
        raise  # файла нет — постоянная ошибка, ретрай не поможет → FAILED
    except storage.StorageError as exc:
        raise TransientImportError(f"хранилище недоступно: {exc}") from exc
    # Удаление НЕ в finally: при transient-сбое чтения файл нужен повторной
    # попытке. Утечки объекта при смерти воркера до удаления снимает beat-задача
    # cleanup_import_artifacts (ниже).
    try:
        storage.delete_object(settings.s3_bucket_tmp, s3_key)
    except storage.StorageError as exc:
        log.warning(
            "import.tmp_object_delete_failed",
            version_id=str(version.id),
            s3_key=s3_key,
            error=str(exc),
        )

    data = _strip_bom(data)
    header_line = data.split(b"\n", 1)[0].decode("utf-8", "replace")
    separator = detect_separator(header_line)

    # В памяти ~одна копия файла: read_csv_batched в polars 1.7.1 принимает
    # только путь (не file-like), поэтому bytes сполятся во временный файл
    # и сразу освобождаются; дальше parse идёт батчами по BATCH_SIZE.
    # Файл закрывается сразу (with tmp), polars открывает его повторно по
    # имени, удаление — в finally ниже (noqa выше — для этой строки).
    tmp = tempfile.NamedTemporaryFile(prefix="import-", suffix=".csv", delete=False)  # noqa: SIM115
    try:
        with tmp:
            tmp.write(data)
            tmp.flush()
        del data  # полную копию файла в памяти больше не держим

        reader = pl.read_csv_batched(
            tmp.name,
            separator=separator,
            has_header=True,
            infer_schema_length=0,        # все колонки как строки → единая нормализация
            truncate_ragged_lines=True,
            batch_size=BATCH_SIZE,
        )
        col_map: dict[str, str] | None = None
        rows_total = 0
        errors: list[RowError] = []

        # --- нормализация батча + upsert батчами в БД (один проход) ---
        rate = Decimal(str(version.rate_to_byn or 1))
        seen_skus: set[str] = set()
        rows_ok = 0

        # Кэши brand/series по имени (сбрасываются при rollback батча).
        brand_cache: dict[str, Brand] = {}
        series_cache: dict[tuple[str, str], Series] = {}

        async def _brand(name: str) -> uuid.UUID:
            key = name.lower().strip()
            if key not in brand_cache:
                brand_cache[key] = await get_or_create_brand(db, name=name)
            return brand_cache[key].id

        async def _series(name: str, brand_id: uuid.UUID, photo: str | None = None) -> uuid.UUID:
            key = (name.lower().strip(), str(brand_id))
            if key not in series_cache:
                series_cache[key] = await get_or_create_series(
                    db, name=name, brand_id=brand_id, photo_key=photo
                )
            return series_cache[key].id

        for batch in _iter_csv_batches(reader):
            if col_map is None:  # первый батч: сопоставление колонок (§7.1)
                col_map = resolve_columns(batch.columns)
            batch = batch.rename({actual: canon for canon, actual in col_map.items()})
            normalized: list[tuple[int, NormalizedRow]] = []
            # Нумерация сквозная между батчами: 1 = заголовок, данные с 2.
            for row_num, raw in enumerate(
                batch.iter_rows(named=True), start=rows_total + 2
            ):
                # Артикул учитываем ДО нормализации: строка может упасть
                # (кривая цена, пустое наименование), но товар в файле есть —
                # архивировать его (ARCHIVE_MISSING/REPLACE) нельзя, иначе одна
                # опечатка в цене молча убрала бы товар из каталога и склада.
                sku_hint = sku_of_row(raw)
                if sku_hint:
                    seen_skus.add(sku_hint)
                res = normalize_row(raw, row_num)
                if isinstance(res, RowError):
                    errors.append(res)
                else:
                    normalized.append((row_num, res))
            rows_total += batch.height

            for chunk in _chunks(normalized, BATCH_SIZE):
                try:
                    for _row_num, nr in chunk:
                        base_byn = (nr.base_price * rate).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
                        brand_id = await _brand(nr.brand)
                        # series_photo (§7, §16 п.17) — «сырое» имя файла фото серии:
                        # сохранится в series.photo_key до появления webp из photo-ZIP.
                        series_id = (
                            await _series(nr.series, brand_id, nr.series_photo)
                            if nr.series else None
                        )
                        has_discount = nr.discount_price is not None
                        # discount_price тоже в валюте CSV → конвертируем в BYN (§17.2),
                        # override_price хранится в BYN наравне с base_price.
                        override_byn = (
                            (nr.discount_price * rate).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
                            if has_discount else None
                        )
                        product, _created = await upsert_product(
                            db,
                            sku=nr.sku,
                            name=nr.name,
                            brand_id=brand_id,
                            series_id=series_id,
                            base_price=base_byn,
                            stock_status=nr.stock_status,
                            price_list_version_id=version.id,
                            override_price=override_byn,
                            update_override=has_discount,
                            stock_qty=nr.stock_qty,
                            # Колонки остатка нет в CSV → не трогаем ранее заведённый остаток.
                            update_stock_qty="stock_qty" in col_map,
                            # Характеристик в CSV нет (§7.1) → импорт прайса их не
                            # затирает: они наполняются выгрузкой поставщика или
                            # вручную (§16 п.47).
                            update_attributes=False,
                            # Бренд и серия — привязка товара к каталогу. Прайс-CSV
                            # может не содержать этих колонок, и тогда файл о них
                            # ничего не знает: уводить существующий товар в бренд
                            # «Прочее» и отвязывать от серии нельзя (§16 п.47).
                            # Колонка есть → значение из файла (в т.ч. пустое).
                            update_brand="brand" in col_map,
                            update_series="series" in col_map,
                        )
                        await add_price_history(
                            db,
                            product_id=product.id,
                            base_price=base_byn,
                            override_price=(
                                override_byn if has_discount else product.override_price
                            ),
                            price_list_version_id=version.id,
                        )
                        seen_skus.add(nr.sku)
                    await db.commit()
                    rows_ok += len(chunk)
                except Exception as exc:
                    await db.rollback()
                    brand_cache.clear()
                    series_cache.clear()
                    log.warning("import.batch_failed", version_id=str(version.id), error=str(exc))
                    for row_num, _nr in chunk:
                        errors.append(RowError(row_num, "_db", f"ошибка записи: {exc}"))

        if col_map is None:
            # Ни одного батча — строк данных в файле нет (read_csv_batched не
            # отдаёт колонки, пока нет батчей). Полный разбор без строк данных
            # дёшев и повторяет семантики прежнего ``read_csv``: пустой файл →
            # NoDataError (FAILED), файл из одного заголовка → DONE 0/0/0 либо
            # _schema-ошибка невалидного заголовка.
            col_map = resolve_columns(
                pl.read_csv(
                    tmp.name,
                    separator=separator,
                    has_header=True,
                    infer_schema_length=0,
                    truncate_ragged_lines=True,
                ).columns
            )
    finally:
        os.unlink(tmp.name)

    # --- архивация отсутствующих (ARCHIVE_MISSING / REPLACE) ---
    if version.import_mode in (ImportMode.ARCHIVE_MISSING, ImportMode.REPLACE) and seen_skus:
        archived = await archive_missing(db, keep_skus=seen_skus)
        await db.commit()
        log.info("import.archived_missing", version_id=str(version.id), count=archived)

    # Отчёт по строкам по порядку: ошибки нормализации и _db-ошибки собирались
    # вперемешку (батчи обрабатывались на лету), сортируем перед записью.
    errors.sort(key=lambda e: e.row_num)
    await _finalize(db, version, ok=rows_ok, err=len(errors),
                    total=rows_total, errors=errors)
    await invalidate_tags(CATALOG_TAG, FILTERS_TAG)
    return rows_ok, len(errors), rows_total


# ----------------------------- helpers -----------------------------

async def _lock_version(db, version_id: uuid.UUID) -> PriceListVersion | None:
    """Вернуть версию и перевести в PROCESSING. None — если не QUEUED (no-op).

    ``FOR UPDATE`` (по образцу ``rollback_version``): при ``acks_late``+
    ``reject_on_worker_lost`` задачу может взять второй воркер до того, как
    первый закоммитит PROCESSING — без блокировки строки оба прошли бы проверку
    QUEUED и импортировали параллельно.
    """
    version = await db.scalar(
        select(PriceListVersion)
        .where(PriceListVersion.id == version_id)
        .with_for_update()
    )
    if version is None or version.status != PriceListVersionStatus.QUEUED:
        return None
    version.status = PriceListVersionStatus.PROCESSING
    version.started_at = datetime.utcnow()
    await db.commit()
    return version


async def _reset_for_retry(version_id: uuid.UUID) -> None:
    """PROCESSING → QUEUED перед повторной доставкой (ретрай transient-сбоя).

    Без ресета повторно доставленная задача ушла бы в no-op «skipped»
    (_lock_version пропускает не-QUEUED). Только из PROCESSING — DONE/FAILED
    не трогаем. FOR UPDATE — как в _lock_version.
    """
    async with _worker_session() as db:
        version = await db.scalar(
            select(PriceListVersion).where(PriceListVersion.id == version_id).with_for_update()
        )
        if version is None or version.status != PriceListVersionStatus.PROCESSING:
            return
        version.status = PriceListVersionStatus.QUEUED
        version.started_at = None
        await db.commit()


async def _finalize(db, version, *, ok: int, err: int, total: int,
                    errors: Sequence[RowError]) -> None:
    version.rows_total = total
    version.rows_ok = ok
    version.rows_error = err
    version.status = PriceListVersionStatus.DONE
    version.finished_at = datetime.utcnow()
    if errors:
        key = f"{version.id}.csv"
        storage.put_bytes(settings.s3_bucket_errors, key, _errors_to_csv(errors),
                          content_type="text/csv")
        version.error_log_key = key
    # In-app уведомление менеджерам (§20.3 IMPORT_DONE, broadcast user_id=None)
    # — в той же транзакции, что и DONE: уведомление атомарно факту (SchemaError
    # тоже проходит здесь — это DONE с одной ошибкой схемы). Коммит ниже.
    notif = await create_notification(
        db,
        type="IMPORT_DONE",
        title="Импорт завершён",
        body=build_import_done_text(version.filename, ok, err, total),
        user_id=None,
        channel=["inapp"],
        payload={
            "version_id": str(version.id),
            "filename": version.filename,
            "rows_ok": ok,
            "rows_error": err,
            "rows_total": total,
        },
    )
    await db.commit()
    # SSE после коммита: событие не должно обгонять запись в ленте (fail-open).
    publish_notification(notification_payload(notif), user_id=None)


async def _mark_failed(version_id: uuid.UUID, message: str) -> None:
    """Пометить версию FAILED при критической ошибке (storage/неожиданное)."""
    async with _worker_session() as db:
        version = await db.scalar(
            select(PriceListVersion).where(PriceListVersion.id == version_id)
        )
        if version is None:
            return
        if version.status not in (PriceListVersionStatus.QUEUED,
                                  PriceListVersionStatus.PROCESSING):
            return
        version.status = PriceListVersionStatus.FAILED
        version.finished_at = datetime.utcnow()
        log.warning("import.marked_failed", version_id=str(version_id), message=message)
        # In-app алёрт менеджерам (§20.3 IMPORT_FAILED) — в той же транзакции,
        # что и FAILED. Вызывается и из run_import (крах задачи), и из
        # beat-reconciler (reconcile_stuck_imports → сюда) — ровно один
        # broadcast на переход версии в FAILED, дубли исключены ранними return.
        notif = await create_notification(
            db,
            type="IMPORT_FAILED",
            title="Импорт не удался",
            body=build_import_failed_text(version.filename, message),
            user_id=None,
            channel=["inapp"],
            payload={
                "version_id": str(version_id),
                "filename": version.filename,
                "reason": message,
            },
        )
        await db.commit()
        # SSE после коммита (fail-open — Redis недоступен не роняет задачу).
        publish_notification(notification_payload(notif), user_id=None)


# ----------------------------- beat-reconciler -----------------------------

# Дедлайн «зависшего» импорта. Soft time limit задачи — 25 минут (workers.py),
# поэтому PROCESSING дольше STUCK_IMPORT_HOURS означает, что воркер умер:
# при acks_late + reject_on_worker_lost задача доставляется повторно, но уходит
# в «skipped» (см. _run_import) и _mark_failed не вызывается — без reconciler'а
# версия висела бы в PROCESSING вечно.
STUCK_IMPORT_HOURS = 6


@celery_app.task(
    bind=True,
    name="app.tasks.import_price_list.reconcile_stuck_imports",
    autoretry_for=(),
)
def reconcile_stuck_imports(self) -> dict:
    """Beat каждые 15 мин: PROCESSING-версии старше 6 ч → FAILED (§7.2)."""
    try:
        return asyncio.run(_reconcile_stuck())
    except Exception as exc:  # непредвиденное — без слепого ретрая
        log.exception("import.reconcile.crashed", error=str(exc))
        return {"status": "error", "error": str(exc)}


async def _reconcile_stuck() -> dict:
    """Перевести зависшие PROCESSING-версии в FAILED через ``_mark_failed``."""
    cutoff = datetime.now(UTC) - timedelta(hours=STUCK_IMPORT_HOURS)
    async with _worker_session() as db:
        stale_ids = (
            await db.scalars(
                select(PriceListVersion.id).where(
                    PriceListVersion.status == PriceListVersionStatus.PROCESSING,
                    PriceListVersion.started_at < cutoff,
                )
            )
        ).all()
    for version_id in stale_ids:
        await _mark_failed(version_id, "импорт прерван: воркер не завершил задачу")
    if stale_ids:
        log.warning(
            "import.reconciled_stale",
            count=len(stale_ids),
            older_than_hours=STUCK_IMPORT_HOURS,
        )
    return {"status": "ok", "reconciled": len(stale_ids)}


# ----------------------------- cleanup артефактов S3 (FP-12) -----------------------------

TMP_UPLOAD_RETENTION_DAYS = 7    # tmp-uploads: исходник CSV (утечка — воркер умер до delete)
ERROR_LOG_RETENTION_DAYS = 90    # error-logs: CSV-отчёты об ошибках строк


@celery_app.task(
    bind=True,
    name="app.tasks.import_price_list.cleanup_import_artifacts",
    autoretry_for=(),
)
def cleanup_import_artifacts(self) -> dict:
    """Beat раз в сутки: старые tmp-uploads (>7 д) и error-logs (>90 д) → удалить.

    Без неё tmp-uploads текут при смерти воркера посреди импорта (delete в
    _process не выполнится), а отчёты об ошибках копятся бессрочно.
    """
    try:
        return _cleanup_artifacts()
    except Exception as exc:
        log.exception("import.cleanup.crashed", error=str(exc))
        return {"status": "error", "error": str(exc)}


def _cleanup_artifacts() -> dict:
    now = datetime.now(UTC)
    deleted = {"tmp": 0, "errors": 0, "failed": 0}
    for bucket, days in (
        (settings.s3_bucket_tmp, TMP_UPLOAD_RETENTION_DAYS),
        (settings.s3_bucket_errors, ERROR_LOG_RETENTION_DAYS),
    ):
        cutoff = now - timedelta(days=days)
        for obj in storage.list_objects(bucket):
            if obj.last_modified >= cutoff:
                continue
            try:
                storage.delete_object(bucket, obj.key)
                deleted["tmp" if bucket == settings.s3_bucket_tmp else "errors"] += 1
            except storage.StorageError as exc:
                deleted["failed"] += 1
                log.warning(
                    "import.cleanup_delete_failed",
                    bucket=bucket,
                    key=obj.key,
                    error=str(exc),
                )
    log.info("import.cleanup_done", **deleted)
    return {"status": "ok", **deleted}


def _errors_to_csv(errors: Sequence[RowError]) -> bytes:
    """CSV-отчёт об ошибках импорта (§7.1): номер строки, колонка, сообщение.

    ``column``/``message`` содержат фрагменты присланного CSV — недоверенный
    ввод, поэтому проходят ``spreadsheet_cell`` (§11), иначе значение из файла
    отчёта вычислилось бы в Excel. ``row_num`` — число, его оборачивать не
    нужно; заголовок колонок не трогаем.
    """
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["row", "column", "message"])
    for e in errors:
        writer.writerow([e.row_num, spreadsheet_cell(e.column),
                         spreadsheet_cell(e.message)])
    return buf.getvalue().encode("utf-8")


def _strip_bom(data: bytes) -> bytes:
    return data.decode("utf-8-sig").encode("utf-8")


def _iter_csv_batches(reader) -> Iterator:
    """Итерация по батчам BatchedCsvReader до конца файла (None → стоп)."""
    while True:
        batches = reader.next_batches(1)
        if not batches:
            return
        yield from batches


def _chunks(seq: Sequence, size: int) -> Iterator[list]:
    for i in range(0, len(seq), size):
        yield list(seq[i : i + size])
