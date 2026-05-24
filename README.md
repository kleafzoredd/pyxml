# pyxml

Чистая Python-библиотека для работы с XML и HTML — аналог libxml2 без зависимостей.

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Tests](https://img.shields.io/badge/tests-167%20passed-brightgreen)

---

## Содержание

- [Возможности](#возможности)
- [Установка](#установка)
- [Быстрый старт](#быстрый-старт)
- [Парсинг XML](#парсинг-xml)
- [Парсинг HTML](#парсинг-html)
- [XPath](#xpath)
- [CSS-селекторы](#css-селекторы)
- [Fluent Builder API](#fluent-builder-api)
- [Сериализация](#сериализация)
- [Валидация](#валидация)
- [XSLT-трансформации](#xslt-трансформации)
- [JSON и dict](#json-и-dict)
- [Dataclass-маппинг](#dataclass-маппинг)
- [SAX потоковый парсер](#sax-потоковый-парсер)
- [Async API](#async-api)
- [Пространства имён](#пространства-имён)
- [API справочник](#api-справочник)

---

## Возможности

| Модуль | Что делает |
|---|---|
| **XML-парсер** | Рекурсивный парсер с нуля: пространства имён, CDATA, DTD-сущности, char refs |
| **HTML-парсер** | Лентяй-парсер в стиле HTML5: автозакрытие тегов, void-элементы, raw-текст |
| **XPath 1.0 + 2.0** | Все 9 осей, предикаты, 35+ встроенных функций, кэш выражений |
| **CSS-селекторы** | 30+ типов: `:nth-child`, `:not`, `>`, `+`, `~`, `[attr^=]` и др. |
| **Fluent Builder** | `E.div(id="x")[E.p["hello"]]` — строим деревья без лишнего кода |
| **XML-сериализатор** | Round-trip XML, отступы, XML declaration |
| **HTML-сериализатор** | HTML5: void-теги, boolean-атрибуты, DOCTYPE |
| **DTD-валидация** | ELEMENT/ATTLIST, уникальность ID, IDREF |
| **XSD-валидация** | xs:sequence/choice, встроенные типы, minOccurs/maxOccurs |
| **XSLT 1.0** | for-each, choose, call-template, sort, переменные, AVT |
| **JSON/dict** | Конвертация XML ↔ dict ↔ JSON в обе стороны |
| **Dataclass-маппинг** | `@xml_element` декоратор — XML ↔ Python dataclass |
| **SAX** | Потоковый парсер для больших файлов без построения DOM |
| **Async** | `await parse_xml_async()`, `async for event in sax_events_async()` |

---

## Установка

```bash
git clone https://github.com/ВАШ_ЛОГИН/pyxml.git
cd pyxml
pip install -e .
```

Зависимостей нет — только стандартная библиотека Python 3.10+.

---

## Быстрый старт

```python
import pyxml

# Парсим XML
doc = pyxml.parse_xml('<catalog><book id="1"><title>Python</title></book></catalog>')

# Получаем элементы
book = doc.root.find("book")
print(book["id"])           # "1"
print(book["title"].text)   # "Python"

# XPath
titles = pyxml.xpath("//title", doc)

# CSS-селектор
books = pyxml.css("book[id]", doc)

# Сериализация обратно в строку
xml = pyxml.to_xml(doc, indent="  ")
```

---

## Парсинг XML

```python
import pyxml

# Из строки
doc = pyxml.parse_xml('<root attr="1"><child>text</child></root>')

# Из байт (кодировка определяется автоматически)
doc = pyxml.parse_xml(b'<?xml version="1.0" encoding="utf-8"?><root/>')

# Из файла
doc = pyxml.parse_xml_file("data.xml")

# pathlib.Path тоже работает
import pathlib
doc = pyxml.parse_xml_file(pathlib.Path("data.xml"))

# Доступ к элементам
root = doc.root
root.tag          # "root"
root.get("attr")  # "1"  — или root["attr"]
root.text         # прямой текст
root.text_content # весь текст включая потомков

# Обход дерева
for child in root:             # итерация по дочерним Element
    print(child.tag)

root.find("child")             # первый дочерний с тегом
root.find_all("child")         # все дочерние с тегом
root.find_recursive("child")   # поиск вглубь
root.iter_elements()           # итератор по всем потомкам-элементам

# Изменение
root["new_attr"] = "value"
root.set("key", "val")
root.remove_attr("key")
del root["key"]

# Клонирование
clone = root.clone(deep=True)

# Сравнение деревьев
doc1.root == doc2.root   # структурное равенство
```

---

## Парсинг HTML

```python
doc = pyxml.parse_html("""
<!DOCTYPE html>
<html>
  <head><title>Страница</title></head>
  <body>
    <h1 class="title">Привет</h1>
    <ul>
      <li>один
      <li>два
      <li>три
    </ul>
    <br>
    <input type="text" disabled>
  </body>
</html>
""")

# HTML-парсер автоматически:
# - закрывает незакрытые <li>, <p>, <tr> и др.
# - обрабатывает void-элементы (<br>, <img>, <input> и т.д.)
# - сохраняет <script> и <style> как raw-текст
# - понимает boolean-атрибуты (disabled, checked, ...)

doc = pyxml.parse_html_file("page.html")
```

---

## XPath

```python
doc = pyxml.parse_xml("""
<catalog>
  <book id="b1" lang="ru"><title>Чистый код</title><price>35</price></book>
  <book id="b2" lang="en"><title>Python</title><price>42</price></book>
</catalog>
""")

# Основные выражения
pyxml.xpath("//book", doc)                    # все <book>
pyxml.xpath("/catalog/book", doc)             # дочерние книги
pyxml.xpath("//book[@lang='en']", doc)        # по атрибуту
pyxml.xpath("//book[price > 40]", doc)        # числовое сравнение
pyxml.xpath("//book[1]", doc)                 # первый
pyxml.xpath("//title/text()", doc)            # текстовые узлы

# Функции XPath 1.0
pyxml.xpath("count(//book)", doc)             # 2.0
pyxml.xpath("string(//title)", doc)           # "Чистый код"
pyxml.xpath("contains(//title, 'код')", doc)  # True
pyxml.xpath("starts-with(@id, 'b')", doc.root.find("book"))

# Функции XPath 2.0
pyxml.xpath("upper-case(//title)", doc)       # "ЧИСТЫЙ КОД"
pyxml.xpath("matches(//title, 'код', 'i')", doc)  # True (regex)
pyxml.xpath("replace(//title, 'код', 'code')", doc)
pyxml.xpath("max(//price)", doc)              # 42.0
pyxml.xpath("min(//price)", doc)              # 35.0
pyxml.xpath("ends-with(@id, '2')", ...)

# Оси
book = doc.root.find("book")
book.xpath("following-sibling::book")   # следующие siblings
book.xpath("ancestor::catalog")         # предки
book.xpath("descendant::title")         # все потомки title
book.xpath("self::book")                # сам элемент

# Кэш — выражения компилируются один раз
pyxml.clear_xpath_cache()  # очистить если нужно

# Shorthand прямо на элементе
doc.root.xpath("//book[@lang='ru']")
```

**Поддерживаемые оси:** `child`, `descendant`, `descendant-or-self`, `parent`, `self`, `ancestor`, `ancestor-or-self`, `following-sibling`, `preceding-sibling`, `attribute`

---

## CSS-селекторы

```python
html = pyxml.parse_html(open("page.html").read())

# Базовые
pyxml.css("p", html)              # по тегу
pyxml.css("#main", html)          # по id
pyxml.css(".active", html)        # по классу
pyxml.css(".btn.primary", html)   # несколько классов

# Атрибуты
pyxml.css("[href]", html)               # наличие атрибута
pyxml.css('[type="text"]', html)        # равенство
pyxml.css('[href^="https"]', html)      # начинается с
pyxml.css('[href$=".pdf"]', html)       # заканчивается на
pyxml.css('[class*="container"]', html) # содержит

# Комбинаторы
pyxml.css("div p", html)      # потомок
pyxml.css("ul > li", html)    # прямой дочерний
pyxml.css("h1 + p", html)     # соседний следующий
pyxml.css("h1 ~ p", html)     # все следующие siblings

# Псевдоклассы
pyxml.css("li:first-child", html)
pyxml.css("li:last-child", html)
pyxml.css("li:nth-child(2)", html)
pyxml.css("li:nth-child(odd)", html)
pyxml.css("li:nth-child(2n+1)", html)
pyxml.css("p:not(.hidden)", html)
pyxml.css("div:has(img)", html)   # содержит img-потомка
pyxml.css("p:empty", html)

# Несколько селекторов
pyxml.css("h1, h2, h3", html)

# Первый найденный
pyxml.css_one("#hero h1", html)

# Проверить один элемент
pyxml.css_matches(".active", element)

# Shorthand на элементе / документе
html.css("a[href]")
html.root.css_one("#main")
```

---

## Fluent Builder API

```python
from pyxml.builder import E, Doc

# E — фабрика элементов
# Атрибуты через kwargs, _ убирается из имени (_class → class)
el = E.person(id="1", _class="user")["Alice"]
# → <person id="1" class="user">Alice</person>

# Вложенные элементы
catalog = E.catalog[
    E.book(id="b1")[
        E.title["Python"],
        E.price["42"],
        E.author["Гвидо"],
    ],
    E.book(id="b2")[
        E.title["Чистый код"],
        E.price["35"],
    ],
]
xml = catalog.to_xml(indent="  ")

# Doc — строит полный Document
doc = Doc("root")[
    E.item(id="1")["первый"],
    E.item(id="2")["второй"],
]
print(doc.to_xml(indent="  "))

# Контекст-менеджер для вложенных структур
with Doc("html") as d:
    with d.node("head"):
        d.tag("title", _text="Моя страница")
        d.tag("meta", charset="utf-8")
    with d.node("body", _class="main"):
        d.tag("h1", _text="Привет")
        d.tag("p", _text="Контент")
        d.comment("конец страницы")

html_str = d.to_html(indent="  ")
```

---

## Сериализация

```python
# XML
pyxml.to_xml(doc)                          # компактный
pyxml.to_xml(doc, indent="  ")             # с отступами
pyxml.to_xml(doc, xml_declaration=False)   # без заголовка
pyxml.to_xml(doc, encoding="windows-1251") # другая кодировка

# HTML
pyxml.to_html(doc)
pyxml.to_html(doc, indent="  ")

# Прямо на элементе (через builder)
E.root[E.child["text"]].to_xml(indent="  ")
```

---

## Валидация

### DTD

```python
DTD = """
<!ELEMENT catalog (book+)>
<!ELEMENT book    (title, price)>
<!ATTLIST book
    id    ID       #REQUIRED
    lang  NMTOKEN  #IMPLIED>
<!ELEMENT title (#PCDATA)>
<!ELEMENT price (#PCDATA)>
"""

doc = pyxml.parse_xml(xml_source)
result = pyxml.validate_dtd(doc, dtd_source=DTD)

result.valid          # True / False
result.errors         # список ошибок
for err in result.errors:
    print(err.message, err.element)
```

### XSD

```python
XSD = """<?xml version="1.0"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:element name="person">
    <xs:complexType>
      <xs:sequence>
        <xs:element name="name" type="xs:string"  minOccurs="1" maxOccurs="1"/>
        <xs:element name="age"  type="xs:integer" minOccurs="0" maxOccurs="1"/>
      </xs:sequence>
      <xs:attribute name="id" type="xs:integer" use="required"/>
    </xs:complexType>
  </xs:element>
</xs:schema>"""

doc = pyxml.parse_xml('<person id="42"><name>Алиса</name><age>25</age></person>')
result = pyxml.validate_xsd(doc, xsd_source=XSD)
print(result.valid)  # True
```

**Поддерживаемые XSD-типы:** `string`, `integer`, `decimal`, `float`, `boolean`, `date`, `dateTime`, `time` и другие.

---

## XSLT-трансформации

```python
from pyxml.xslt import XSLTTransformer

# Identity transform (копирует дерево как есть)
xsl = pyxml.parse_xml("""<?xml version="1.0"?>
<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
  <xsl:template match="@*|node()">
    <xsl:copy>
      <xsl:apply-templates select="@*|node()"/>
    </xsl:copy>
  </xsl:template>
</xsl:stylesheet>""")

transformer = XSLTTransformer(xsl)
result_doc = transformer.transform(source_doc)
result_str = transformer.transform_to_string(source_doc)

# Пример: сортировка элементов
xsl = pyxml.parse_xml("""<?xml version="1.0"?>
<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
  <xsl:output method="xml" omit-xml-declaration="yes" indent="yes"/>
  <xsl:template match="/">
    <catalog>
      <xsl:for-each select="//book">
        <xsl:sort select="@price" data-type="number" order="ascending"/>
        <book title="{title}" price="{@price}"/>
      </xsl:for-each>
    </catalog>
  </xsl:template>
</xsl:stylesheet>""")
```

**Поддерживаемые инструкции:** `xsl:template`, `xsl:apply-templates`, `xsl:call-template`, `xsl:for-each`, `xsl:if`, `xsl:choose/when/otherwise`, `xsl:value-of`, `xsl:copy-of`, `xsl:copy`, `xsl:element`, `xsl:attribute`, `xsl:variable`, `xsl:param`, `xsl:sort`, `xsl:output`, Attribute Value Templates `{expr}`

---

## JSON и dict

```python
import pyxml

doc = pyxml.parse_xml("""
<catalog>
  <book id="1"><title>Python</title><price>42</price></book>
</catalog>
""")

# XML → dict
d = pyxml.to_dict(doc.root)
# {
#   "tag": "catalog",
#   "children": [
#     {"tag": "book", "@attrs": {"id": "1"},
#      "children": [{"tag": "title", "#text": "Python"}, ...]}
#   ]
# }

# XML → JSON
json_str = pyxml.to_json(doc.root, indent=2)

# dict → XML
el = pyxml.from_dict({
    "tag": "person",
    "@attrs": {"id": "5"},
    "children": [
        {"tag": "name", "#text": "Алиса"},
        {"tag": "age",  "#text": "30"},
    ]
})

# JSON → XML
el = pyxml.from_json('{"tag": "root", "children": [...]}')

# Shorthand прямо на элементе
doc.root.to_dict()
doc.root.to_json(indent=2)
```

---

## Dataclass-маппинг

```python
from dataclasses import dataclass
from pyxml.convert import xml_element, xml_attr, xml_child, xml_text

@xml_element("book")
@dataclass
class Book:
    id:     str   = xml_attr()                # атрибут
    title:  str   = xml_child(default="")     # дочерний элемент
    price:  float = xml_child(default=0.0)    # с приведением типа
    tags:   list  = xml_child(name="tag", many=True)  # список

# XML → dataclass
xml = '<book id="b1"><title>Python</title><price>42.0</price><tag>dev</tag><tag>beginner</tag></book>'
book = Book.from_xml(pyxml.parse_xml(xml).root)
print(book.id)     # "b1"
print(book.title)  # "Python"
print(book.price)  # 42.0
print(book.tags)   # ["dev", "beginner"]

# dataclass → XML
el = book.to_xml()
print(pyxml.to_xml(el))
```

---

## SAX потоковый парсер

Для файлов большого размера, когда строить весь DOM в памяти нецелесообразно:

```python
from pyxml.sax import SAXParser, ContentHandler

class MyHandler(ContentHandler):
    def start_element(self, tag, attrs, ns_map):
        print(f"Открыт: <{tag}>", attrs)

    def end_element(self, tag):
        print(f"Закрыт: </{tag}>")

    def characters(self, data):
        if data.strip():
            print(f"Текст: {data!r}")

    def comment(self, data):
        print(f"Комментарий: {data}")

# Из строки
SAXParser().parse('<root><a id="1">привет</a></root>', MyHandler())

# Из файла (читает чанками, не грузит всё в память)
SAXParser().parse_file("huge_file.xml", MyHandler())

# Пример — подсчёт элементов без DOM
class Counter(ContentHandler):
    def __init__(self):
        self.counts = {}
    def start_element(self, tag, attrs, ns_map):
        self.counts[tag] = self.counts.get(tag, 0) + 1

counter = Counter()
SAXParser().parse_file("data.xml", counter)
print(counter.counts)
```

---

## Async API

```python
import asyncio
import pyxml

async def main():
    # Асинхронный парсинг (не блокирует event loop)
    doc = await pyxml.parse_xml_async('<root><item>hello</item></root>')
    doc = await pyxml.parse_html_async(html_string)

    # Асинхронное чтение файла
    doc = await pyxml.parse_xml_file_async("data.xml")
    doc = await pyxml.parse_html_file_async("page.html")

    # Потоковые SAX-события через async generator
    async for event, data in pyxml.sax_events_async(xml_source):
        if event == "start":
            tag, attrs, ns_map = data
            print(f"открыт <{tag}>")
        elif event == "end":
            print(f"закрыт </{data}>")
        elif event == "text":
            print(f"текст: {data!r}")

asyncio.run(main())
```

---

## Пространства имён

```python
doc = pyxml.parse_xml("""<?xml version="1.0"?>
<root xmlns:dc="http://purl.org/dc/elements/1.1/"
      xmlns:atom="http://www.w3.org/2005/Atom">
  <dc:title>Мой фид</dc:title>
  <atom:entry>
    <dc:title>Запись 1</dc:title>
  </atom:entry>
</root>""")

DC   = "http://purl.org/dc/elements/1.1/"
ATOM = "http://www.w3.org/2005/Atom"

# Поиск по URI пространства имён
title = doc.root.find_ns("title", DC)
entry = doc.root.find_ns("entry", ATOM)

# Clark notation: {uri}localname
title = doc.root.find_clark(f"{{{DC}}}title")
all_titles = doc.root.find_all_clark(f"{{{DC}}}title")

# Элемент знает свой namespace
print(title.tag)   # "title"  (без префикса)
print(title.ns)    # "http://purl.org/dc/elements/1.1/"
print(title.ns_map)  # {"dc": "http://...", "atom": "http://..."}
```

---

## API справочник

### Парсинг

```python
pyxml.parse_xml(source: str | bytes) -> Document
pyxml.parse_xml_file(path: str | Path) -> Document
pyxml.parse_html(source: str | bytes) -> Document
pyxml.parse_html_file(path: str | Path) -> Document

# Async
await pyxml.parse_xml_async(source) -> Document
await pyxml.parse_html_async(source) -> Document
await pyxml.parse_xml_file_async(path) -> Document
await pyxml.parse_html_file_async(path) -> Document
async for event, data in pyxml.sax_events_async(source)
```

### Document

```python
doc.root          # корневой Element
doc.version       # "1.0"
doc.encoding      # "utf-8"
doc.standalone    # True / False / None
doc.doctype       # DocumentType | None

# Создание узлов
doc.create_element(tag, ns=None)
doc.create_text(data)
doc.create_comment(data)
doc.create_cdata(data)
doc.create_pi(target, data)

# XPath и CSS прямо на документе
doc.xpath("//item")
doc.css("ul > li")
doc.css_one("#main")
```

### Element

```python
el.tag            # имя тега
el.ns             # URI пространства имён или None
el.attrs          # dict атрибутов
el.ns_map         # dict prefix→URI

# Атрибуты
el.get("attr")          # → str | None
el.set("attr", "val")
el.has("attr")
el.remove_attr("attr")
el["attr"]              # → str | None
el["attr"] = "val"
del el["attr"]

# Текст
el.text            # прямой текст (первый Text-дочерний)
el.text_content    # весь текст включая потомков

# Поиск
el.find("tag")                     # первый дочерний
el.find_all("tag")                 # все дочерние
el.find_recursive("tag")           # поиск вглубь
el.find_all_recursive("tag")       # все вглубь
el.find_ns("tag", "http://...")    # с namespace
el.find_clark("{http://...}tag")   # Clark notation

# Обход
for child in el:            # дочерние Element-ы
el[0], el[-1]               # по индексу
len(el)                     # кол-во дочерних элементов
el.iter()                   # depth-first все узлы
el.iter_elements()          # только Element-ы

# Дерево
el.parent
el.children           # list всех дочерних
el.first_child / el.last_child
el.next_sibling / el.prev_sibling
el.append_child(node)
el.remove_child(node)
el.insert_before(new, ref)
el.clone(deep=True)

# XPath / CSS
el.xpath("//child")
el.css("div.active")
el.css_one("p:first-child")

# Конвертация
el.to_dict()
el.to_json(indent=2)
el == other_el    # структурное равенство
```

### Валидация

```python
result = pyxml.validate_dtd(doc, dtd_source="...", use_internal=True)
result = pyxml.validate_xsd(doc, xsd_source="...")

result.valid              # bool
result.errors             # list[ValidationError]
err.message               # str
err.element               # имя тега
```

### XPath-функции

| Функция | Описание |
|---|---|
| `count(nodes)` | количество узлов |
| `string(x)` | строковое значение |
| `number(x)` | числовое значение |
| `boolean(x)` | булево значение |
| `not(x)` | отрицание |
| `last()` | индекс последнего узла в контексте |
| `position()` | текущая позиция |
| `name(node?)` | имя тега |
| `concat(a, b, ...)` | конкатенация строк |
| `contains(s, sub)` | содержит подстроку |
| `starts-with(s, pfx)` | начинается с |
| `ends-with(s, sfx)` | заканчивается на (XPath 2.0) |
| `substring-before(s, sep)` | до разделителя |
| `substring-after(s, sep)` | после разделителя |
| `normalize-space(s)` | убрать лишние пробелы |
| `string-length(s)` | длина строки |
| `substring(s, n, len?)` | подстрока |
| `translate(s, from, to)` | замена символов |
| `upper-case(s)` | в верхний регистр (XPath 2.0) |
| `lower-case(s)` | в нижний регистр (XPath 2.0) |
| `matches(s, pat, flags?)` | regex-совпадение (XPath 2.0) |
| `replace(s, pat, rep)` | regex-замена (XPath 2.0) |
| `sum(nodes)` | сумма числовых значений |
| `min(nodes)` | минимум (XPath 2.0) |
| `max(nodes)` | максимум (XPath 2.0) |
| `abs(x)` | абсолютное значение (XPath 2.0) |
| `floor(x)` / `ceiling(x)` / `round(x)` | округление |
| `empty(x)` | пустой набор? (XPath 2.0) |
| `exists(x)` | непустой набор? (XPath 2.0) |
| `reverse(nodes)` | обратный порядок (XPath 2.0) |
| `distinct-values(nodes)` | уникальные значения (XPath 2.0) |

---

## Структура проекта

```
pyxml/
├── pyxml/
│   ├── __init__.py          # публичный API
│   ├── node.py              # DOM: Document, Element, Text, Comment, ...
│   ├── errors.py            # иерархия исключений
│   ├── parsers/
│   │   ├── xml_parser.py    # XML-парсер (рекурсивный спуск)
│   │   └── html_parser.py   # HTML-парсер (lenient)
│   ├── xpath/
│   │   └── __init__.py      # XPath 1.0+2.0 (токенизатор + AST + вычислитель)
│   ├── css.py               # CSS selector engine
│   ├── builder.py           # fluent builder API (E, Doc)
│   ├── serializers/
│   │   └── __init__.py      # XMLSerializer, HTMLSerializer
│   ├── validation/
│   │   └── __init__.py      # DTDValidator, XSDValidator
│   ├── xslt.py              # XSLT 1.0 трансформер
│   ├── convert.py           # XML↔dict/JSON, dataclass маппинг
│   ├── sax.py               # SAX потоковый парсер
│   └── asyncio_parser.py    # async обёртки
├── tests/
│   ├── test_all.py          # базовые тесты (55)
│   ├── test_new.py          # тесты новых возможностей (70)
│   └── test_advanced.py     # тесты XSLT, XPath 2.0, NS (42)
├── setup.py
└── README.md
```

---

## Запуск тестов

```bash
python tests/test_all.py
python tests/test_new.py
python tests/test_advanced.py
```

Все 167 тестов должны пройти без ошибок.

---

## Лицензия

MIT — используйте свободно в любых проектах.
