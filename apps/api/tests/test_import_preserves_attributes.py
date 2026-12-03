"""Характеристики и привязка к каталогу при импорте прайс-листа (§16 п.47).

Дефект, который закрывает этот файл: ``upsert_product`` писал
``product.attributes = attributes or {}`` при каждом обновлении, а CSV-импорт
характеристик не передаёт (колонки нет в §7.1). Товар, попавший в прайс-CSV,
терял заполненные характеристики. Тем же правилом затирались ``brand_id``/
``series_id``: CSV без колонок brand/series уводил товар в бренд «Прочее» и
отвязывал от серии.

Слои:
  1. Репозиторий: флаги ``update_attributes``/``update_brand``/``update_series``
     отделяют «поле не задано» от «поле пустое».
  2. Задача импорта: реальный CSV-импорт не трогает характеристики и привязку,
     если файла о них не знает; если колонка в файле есть — обновляет.
"""
from decimal import Decimal

import pytest
from sqlalchemy import select

import app.tasks.import_price_list as import_task
from app.models.catalog import Brand, PriceListVersion, Product, Series
from app.models.enums import ImportMode, PriceListVersionStatus, UserRole
from app.repositories.catalog import upsert_product
from tests.conftest import create_brand, create_product, create_series, create_user

MANAGER_EMAIL = "manager@example.by"
ATTRIBUTES = {
    "color": "красный",
    "ip_rating": "IP65",
    "material": "ABS",
    "dimensions_mm": "100x60x40",
}


async def _make_version(sf, *, manager, filename="p.csv", mode=ImportMode.UPSERT):
    async with sf() as s:
        v = PriceListVersion(
            uploaded_by=manager.id,
            filename=filename,
            import_mode=mode,
            status=PriceListVersionStatus.QUEUED,
            base_currency="BYN",
            rate_to_byn=1,
            rate_source="MANUAL",
        )
        s.add(v)
        await s.commit()
        await s.refresh(v)
        return v


def _patch_storage(monkeypatch, csv_bytes):
    """Мокаем S3: get_bytes отдаёт CSV, put_bytes (отчёт) — no-op."""
    monkeypatch.setattr(import_task.storage, "get_bytes", lambda b, k: csv_bytes)
    monkeypatch.setattr(import_task.storage, "put_bytes", lambda *a, **k: None)


# ===========================================================================
# 1. Репозиторий: флаги «поле не задано» vs «поле пустое»
# ===========================================================================
@pytest.mark.asyncio
class TestUpsertProductFlags:
    async def test_attributes_kept_when_not_requested(self, session_factory):
        """update_attributes=False — характеристики остаются как есть."""
        product = await create_product(
            session_factory, sku="A-1", name="Widget", attributes=dict(ATTRIBUTES)
        )
        async with session_factory() as s:
            updated, created = await upsert_product(
                s,
                sku="A-1",
                name="Widget new",
                brand_id=None,
                series_id=None,
                base_price=Decimal("10.00"),
                attributes=None,
                update_attributes=False,
            )
            await s.commit()
            assert created is False
            assert updated.id == product.id
            assert updated.attributes == ATTRIBUTES

    async def test_attributes_replaced_when_requested(self, session_factory):
        """update_attributes=True — значение из источника применяется."""
        await create_product(
            session_factory, sku="A-2", name="Widget", attributes=dict(ATTRIBUTES)
        )
        async with session_factory() as s:
            updated, _created = await upsert_product(
                s,
                sku="A-2",
                name="Widget",
                brand_id=None,
                series_id=None,
                base_price=Decimal("10.00"),
                attributes={"color": "синий"},
                update_attributes=True,
            )
            await s.commit()
            assert updated.attributes == {"color": "синий"}

    async def test_attributes_cleared_explicitly(self, session_factory):
        """Явное «характеристики стёрты» — пустой словарь, а не «не задано»."""
        await create_product(
            session_factory, sku="A-3", name="Widget", attributes=dict(ATTRIBUTES)
        )
        async with session_factory() as s:
            updated, _created = await upsert_product(
                s,
                sku="A-3",
                name="Widget",
                brand_id=None,
                series_id=None,
                base_price=Decimal("10.00"),
                attributes={},
                update_attributes=True,
            )
            await s.commit()
            assert updated.attributes == {}

    async def test_brand_and_series_kept_when_not_requested(self, session_factory):
        """CSV без колонок brand/series не уводит товар в «Прочее»."""
        brand = await create_brand(session_factory, name="KEAZ")
        series = await create_series(session_factory, brand=brand, name="OptiBox Pro")
        product = await create_product(
            session_factory, sku="A-4", name="Widget", brand=brand, series=series
        )
        async with session_factory() as s:
            updated, _created = await upsert_product(
                s,
                sku="A-4",
                name="Widget",
                brand_id=None,
                series_id=None,
                base_price=Decimal("10.00"),
                update_brand=False,
                update_series=False,
            )
            await s.commit()
            assert updated.brand_id == product.brand_id
            assert updated.series_id == product.series_id

    async def test_new_product_takes_brand_and_series_anyway(self, session_factory):
        """Новый товар создаётся с теми значениями, что есть в источнике."""
        brand = await create_brand(session_factory, name="KEAZ")
        series = await create_series(session_factory, brand=brand, name="OptiBox Pro")
        async with session_factory() as s:
            created_product, created = await upsert_product(
                s,
                sku="A-5",
                name="Widget",
                brand_id=brand.id,
                series_id=series.id,
                base_price=Decimal("10.00"),
                update_attributes=False,
                update_brand=False,
                update_series=False,
            )
            await s.commit()
            assert created is True
            assert created_product.brand_id == brand.id
            assert created_product.series_id == series.id


# ===========================================================================
# 2. Задача импорта: реальный CSV не затирает характеристики
# ===========================================================================
@pytest.mark.asyncio
class TestImportKeepsCharacteristics:
    async def test_csv_without_brand_and_series_keeps_attributes_and_links(
        self, session_factory, monkeypatch
    ):
        """Прайс-CSV без колонок brand/series: характеристики и привязка целы."""
        mgr = await create_user(session_factory, email=MANAGER_EMAIL, role=UserRole.MANAGER)
        brand = await create_brand(session_factory, name="KEAZ")
        series = await create_series(session_factory, brand=brand, name="OptiBox Pro")
        product = await create_product(
            session_factory,
            sku="382522",
            name="Прожектор",
            brand=brand,
            series=series,
            attributes=dict(ATTRIBUTES),
        )
        version = await _make_version(session_factory, manager=mgr)
        monkeypatch.setattr(import_task, "_worker_session", session_factory)
        _patch_storage(monkeypatch, "sku;name;base_price\n382522;Прожектор новый;9\n".encode())

        await import_task._run_import(version.id)

        async with session_factory() as s:
            updated = (
                await s.execute(select(Product).where(Product.sku == "382522"))
            ).scalar_one()
            assert updated.base_price == Decimal("9.00")
            # Характеристики на месте — импорт прайса их не знает (§7.1).
            assert updated.attributes == ATTRIBUTES
            # Бренд и серия на месте — в файле таких колонок нет.
            assert updated.brand_id == product.brand_id
            assert updated.series_id == product.series_id

    async def test_csv_with_brand_column_updates_brand_but_keeps_attributes(
        self, session_factory, monkeypatch
    ):
        """Колонка brand в файле есть → бренд обновляется, характеристики целы."""
        mgr = await create_user(session_factory, email=MANAGER_EMAIL, role=UserRole.MANAGER)
        old_brand = await create_brand(session_factory, name="Прочее")
        new_brand = await create_brand(session_factory, name="KEAZ")
        await create_product(
            session_factory,
            sku="382526",
            name="Прожектор",
            brand=old_brand,
            attributes=dict(ATTRIBUTES),
        )
        version = await _make_version(session_factory, manager=mgr)
        monkeypatch.setattr(import_task, "_worker_session", session_factory)
        _patch_storage(monkeypatch, "sku;name;brand;base_price\n382526;Прожектор;KEAZ;9\n".encode())

        await import_task._run_import(version.id)

        async with session_factory() as s:
            updated = (
                await s.execute(select(Product).where(Product.sku == "382526"))
            ).scalar_one()
            assert updated.brand_id == new_brand.id
            assert updated.attributes == ATTRIBUTES

    async def test_import_does_not_create_junk_series(self, session_factory, monkeypatch):
        """CSV без колонки series не плодит пустые серии."""
        mgr = await create_user(session_factory, email=MANAGER_EMAIL, role=UserRole.MANAGER)
        version = await _make_version(session_factory, manager=mgr)
        monkeypatch.setattr(import_task, "_worker_session", session_factory)
        _patch_storage(monkeypatch, b"sku;name;base_price\nA-9;Widget;9\n")

        await import_task._run_import(version.id)

        async with session_factory() as s:
            series_rows = (await s.execute(select(Series))).scalars().all()
            assert series_rows == []
