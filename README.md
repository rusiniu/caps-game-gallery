# CapsGame Gallery

Галерея фишек игры **CapsGame**. Показывает все коллекции, разбитые по типам, с логотипами и полным набором фишек в модальном окне.

Сайт полностью статический, размещён на GitHub Pages. Данные о коллекциях хранятся в одном JS-файле, который периодически обновляется скриптом синхронизации.

![CapsGame Gallery](og-preview.png)

---

## Что внутри

| Страница | Назначение |
|---|---|
| `index.html` | Публичная галерея: табы по типам коллекций, мини-сетка, модалка с фишками |
| `og-preview.html` | Шаблон OG-превью 1200×630 для соцсетей (скриншотится в `og-preview.png`) |

### Структура репозитория

``` text
├── index.html # публичная галерея
├── og-preview.html # шаблон OG-превью
├── og-preview.png # готовая картинка для соцсетей (генерируется из шаблона)
├── favicon.svg # иконка сайта
├── css/
│ └── common.css # стили галереи
├── js/
│ └── common.js # общие утилиты (URL картинок, форматирование, данные)
├── data/
│ └── collections.js # снапшот коллекций (генерируется sync.py)
├── build_from_firestore.py # сборка снапшота из дампа базы (полная перезапись)
├── sync.py # скрипт синхронизации с API CapsTradeBot
├── .env.example # Шаблон для секретов
└── .env # секреты (не коммитится)
```

## Как это работает

Данные в `data/collections.js` попадают двумя путями.

### 1. Ручная сборка из дампа базы (build_from_firestore.py)

Основной источник данных. В корень репозитория кладётся дамп capsCollections.json, после чего запускается:


``` bash
python3 build_from_firestore.py
```

Скрипт полностью перезаписывает `data/collections.js`: парсит дамп, приводит типы коллекций к внутреннему формату (common, special, event, community, premium), сортирует по `id` и записывает снапшот. Никакого мержа — что в дампе, то и в файле.

### 2. Автоматическая страховка (sync.py)

Работает по крону и подстраховывает на случай, если ручная сборка давно не запускалась. Забирает список коллекций из API CapsTradeBot и аддитивно мёржит его в текущий снапшот:

- записи с `source: "firestore"` не трогаются вообще;
- записи с `source: "api"` обновляются только по пустым полям;
- отсутствующие в снапшоте коллекции создаются с `source: "api"`, размер при необходимости добивается через probe;
- записи, которых нет в API, не удаляются.

Таким образом, ручная сборка из дампа всегда имеет приоритет, а крон лишь добавляет то, чего в снапшоте ещё нет.

### 3. Отображение

`index.html` читает `window.CAPS_DATA` через `js/common.js`, рисует табы, мини-сетку и модалку. Картинки логотипов и фишек берутся напрямую из Firebase Storage по шаблону URL.

### Формат данных

`data/collections.js`:

```js
window.CAPS_DATA = {
  "generatedAt": "2025-01-01T12:00:00Z",
  "count": 80,
  "collections": [
    {
      "id": "90s",
      "title": "90s",
      "type": "common",
      "size": 21,
      "supply": 175000,
      "releasedAt": "2024-05-01",
      "source": "firestore"   // firestore | api
    }
  ]
};
```

Поля `size`, `supply`, `releasedAt` опциональны. Записи из дампа помечаются `source: "firestore",` записи, добавленные кроном, — `source: "api"`.


## Установка и запуск

### Установка

``` bash
python3 -m venv .venv
source .venv/bin/activate
pip install requests
```

### Настройка

```
cp .env.example .env
# вписать CAPSTRADE_TOKEN, при желании NTFY_*
```

### Ручная сборка из дампа

``` bash
python3 build_from_firestore.py --dry-run   # посмотреть план, ничего не писать
python3 build_from_firestore.py             # перезаписать data/collections.js
python3 build_from_firestore.py --input capsCollections.json --output data/collections.js
```

### Синхронизация по API (страховка)

``` bash
python3 sync.py --dry-run   # только посмотреть план, ничего не писать
python3 sync.py --no-push   # записать data/collections.js, но не коммитить
python3 sync.py             # полный цикл: запись + git commit + push
```

### Cron (пример: раз в сутки в 03:00 UTC)
```
0 3 * * * cd /path/to/repo && /path/to/.venv/bin/python sync.py 2>&1 | logger -t caps-gallery
```

## Обновление данных

### Ручной цикл

- Положить свежий дамп capsCollections.json в корень репозитория.
- Запустить python3 build_from_firestore.py.
- Закоммитить и запушить data/collections.js.

### OG-превью

`og-preview.html` — это HTML-шаблон 1200×630. Готовый `og-preview.png` лежит в репозитории и подключён в мета-тегах `index.html`. После изменения шаблона перегенерируйте PNG

### Зависимости

- **Публичная часть**: ноль зависимостей. Шрифт Inter и Bootstrap Icons подключаются с CDN.
- **`sync.py`**: Python 3.10+, пакет `requests`.

## Лицензия

Данные о коллекциях принадлежат игре CapsGame. Код галереи — внутренний проект сообщества.