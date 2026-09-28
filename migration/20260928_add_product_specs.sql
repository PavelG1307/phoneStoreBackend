-- Характеристики товара: [{ "title": "Дисплей", "items": [{ "name": "Диагональ", "value": "6,3 дюйма" }] }]
-- Накатывать до выката бэкенда с полем specs в модели: Sequelize перечисляет
-- колонки в SELECT явно, и без неё упадёт любой запрос к товарам.
ALTER TABLE "Products"
    ADD COLUMN IF NOT EXISTS specs JSONB NOT NULL DEFAULT '[]'::jsonb
