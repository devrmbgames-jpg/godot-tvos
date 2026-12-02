# Godot 3.6.3: исправления нативного ввода iOS и сборка XCFramework

Ветка: `freature/custom-godot-3-ios`.

Основа — официальный тег `3.6.3-stable`, коммит
[`a3378686f7196db78d7b3cc7947f72a13bc4864c`](https://github.com/godotengine/godot/commit/a3378686f7196db78d7b3cc7947f72a13bc4864c).
В этой ветке собираются обычные шаблоны движка без Mono для iOS 15.0 и новее.

## Что исправлено

В оригинальном 3.6.3 UIKit может доставить событие касания до завершения
инициализации движка. `GodotView::drawView` обрабатывает очередь событий перед
`setupView`, а объект `InputDefault` создаётся позднее, в `Main::setup2()`.
При этом поле `OSIPhone::input` изначально не инициализировано, а путь
`touchesBegan → touch_press → perform_event` обращается к нему без проверки
готовности. Это дефект жизненного цикла нативного ввода.

Изменения:

- Указатели подсистем получают определённые начальные значения. Нативные
  обработчики проверяют готовность ввода до обращения к `InputDefault` и
  настройкам проекта. Готовность включается только после успешного старта.
- Флаги инициализации renderer выставляются после успешного выполнения этапов;
  повторный вход во время настройки и продолжение после ошибки блокируются.
- UIKit начинает принимать новые касания после завершения настройки view и
  движка. Касание, начавшееся раньше, не создаёт ввод позднее по `moved` или
  `ended`: ID выделяется исключительно в `touchesBegan`.
- Частичная отмена освобождает только переданные UIKit касания. ID остальных
  пальцев сохраняются. Неизвестные, повторные и сверхлимитные касания
  безопасно игнорируются.
- При остановке view принятые касания отменяются, а очередь ввода обрабатывается
  в исходном порядке, чтобы не оставлять нажатой эмулируемую кнопку мыши.
  Отмена выполняется до уведомления о потере фокуса. Во время уничтожения
  движка отправка событий уже закрыта.
- Отменённое отпускание очищает состояние `BaseButton`, но не вызывает его
  активацию; отменённое перетаскивание не выполняет drop в `Viewport`.
  Отпускание, синтезируемое при потере фокуса, также помечается отменой.
- Вложенный сброс очереди из обработчика ввода откладывается до завершения
  текущего события. Это сохраняет порядок исходного касания и его мышиной
  эмуляции: отмена не может обогнать исходный `pressed`, в том числе при
  отключённом накоплении событий.

Основной код: [OSIPhone](platform/iphone/os_iphone.mm),
[GodotView](platform/iphone/godot_view.mm),
[renderer](platform/iphone/godot_view_renderer.mm),
[учёт касаний](platform/iphone/iphone_touch_tracker.h),
[InputDefault](main/input_default.cpp), [BaseButton](scene/gui/base_button.cpp),
[Viewport](scene/main/viewport.cpp).

### Граница доказательства причины конкретного краша

Исправлен обнаруженный в исходниках путь раннего обращения к неготовому вводу.
Однако запись Xcode `OSIPhone::touch_press + 336` сама по себе не связывает
конкретное падение с этим путём: для этого нужны полный `.ips`/`.crash`,
совпадающий бинарник приложения и его dSYM. Успешная сборка и тесты ниже не
заменяют воспроизведение на iPhone/iPad и проверку crash rate нового релиза.

Связанный upstream-отчёт о ранних касаниях на Godot 3.6:
[godotengine/godot#102393](https://github.com/godotengine/godot/issues/102393).
Исправление раннего ввода в Godot 4:
[godotengine/godot#105953](https://github.com/godotengine/godot/pull/105953).
Это контекст расследования, а не утверждение, что патч Godot 4 применим к 3.6.3
без изменений или что исходный crash log уже символицирован.

## GitHub Actions

Workflow: [iOS XCFrameworks](.github/workflows/ios_xcframework.yml).

Сборка запускается при push в `freature/custom-godot-3-ios`. Также настроены
проверки соответствующих pull request и `workflow_dispatch`. Кнопка ручного
запуска в интерфейсе GitHub зависит от наличия workflow в default branch;
автоматический запуск по push от этого не зависит.

Сначала выполняются тесты последовательностей касаний. Затем три macOS job
параллельно собирают `release_debug` и `release` для каждой архитектуры.
Независимый Linux job собирает headless Godot из тех же исходников и проверяет
реальную цепочку `InputDefault → Viewport → BaseButton`, включая обычное и
отменённое отпускание, эмуляцию мыши, частичную отмену и drag-and-drop.
Упаковка требует успешного завершения обеих групп проверок.

| Платформа | Архитектуры | Назначение |
|---|---|---|
| iOS device | `arm64` | iPhone и iPad |
| iOS Simulator | `arm64`, `x86_64` | Симулятор на Apple Silicon и Intel |

На macOS дополнительно проверяется владение Objective-C объектами в tracker
при ARC. Для каждого статического архива проверяются архитектура, Mach-O
platform, deployment target, наличие DWARF и линковка реальной точки входа
движка. Packaging объединяет только две архитектуры **симулятора** через
`lipo`, затем использует `xcodebuild -create-xcframework` для отдельных device
и simulator slices. Проверяются итоговый `Info.plist`, SHA-256 и соответствие
всех slices одному коммиту и toolchain.

Параметры CI: `macos-15-intel`, Xcode 26.3, Python 3.12, SCons 4.7.0.
Символы сохранены и в `release_debug`, и в `release`; LTO отключён. Ошибка
объединения статических библиотек теперь передаётся из `SCsub` в SCons и
останавливает сборку.

### Что скачать

В завершившемся успешном запуске Actions скачайте artifact
**`godot-ios-xcframeworks`**. Он содержит:

- `Godot-3.6.3-iOS-XCFrameworks.zip`;
- `Godot-3.6.3-iOS-XCFrameworks.zip.sha256`.

Внутри ZIP находятся:

- `libgodot.iphone.debug.xcframework` — шаблон с `target=release_debug`;
- `libgodot.iphone.release.xcframework` — шаблон с `target=release`;
- `BUILD_INFO.json` — коммит, параметры сборки, версии Xcode/SDK/SCons и хеши;
- `SHA256SUMS` и краткая инструкция.

Финальный artifact хранится 30 дней; промежуточные slices — 7 дней.
Сохраните использованный ZIP вместе с архивом своего релиза.

## Как подключить к проекту

### Уже экспортированный Xcode-проект

1. Распакуйте пакет и выберите debug или release XCFramework согласно
   варианту экспорта игры.
2. Найдите XCFramework движка в экспортированном проекте. Godot 3.6.3 при
   экспорте переименовывает его в `<имя_бинарника>.xcframework`.
3. Замените эту папку целиком выбранным XCFramework, сохранив имя, которое
   уже указано в Xcode-проекте. Не добавляйте вторую копию движка в линковку.
4. Для статической библиотеки используйте **Do Not Embed**. Сохраните
   существующие системные frameworks, linker flags, плагины и ресурсы проекта.
5. Пересоберите приложение, проверьте его на устройстве и сохраните новый
   `.xcarchive` с dSYM. Следующий экспорт из Godot заменит библиотеку снова,
   если не настроен custom template.

### Постоянный custom template для Godot 3.6.3

Экспортёр ожидает ZIP с проектом Xcode и обеими папками
`libgodot.iphone.*.xcframework`. Один ZIP с библиотеками из Actions не является
полным export template.

Можно взять штатный `iphone.zip` версии 3.6.3 и заменить в нём обе папки
XCFramework, сохранив остальное содержимое и структуру. Другой вариант —
использовать `misc/dist/ios_xcode` из этой ветки как основу:

```bash
# Выполнять из корня этого checkout после локальной сборки и package.
python3 - <<'PY'
from pathlib import Path
import shutil
import tempfile

root = Path.cwd()
bundle = root / "bin/ios-xcframework/Godot-3.6.3-iOS-XCFrameworks"
output = root / "bin/iphone-custom-3.6.3"
with tempfile.TemporaryDirectory(prefix="godot-ios-template-") as temporary:
    staging = Path(temporary)
    template = staging / "iphone"
    shutil.copytree(root / "misc/dist/ios_xcode", template)
    for variant in ("debug", "release"):
        name = f"libgodot.iphone.{variant}.xcframework"
        shutil.rmtree(template / name)
        shutil.copytree(bundle / name, template / name)
    shutil.make_archive(str(output), "zip", staging)
print(str(output) + ".zip")
PY
```

Для скачанного artifact укажите в `bundle` путь к распакованной папке
`Godot-3.6.3-iOS-XCFrameworks`. Полученный `iphone-custom-3.6.3.zip` выберите
в настройках экспорта iOS: **Custom Template → Debug** и **Release**.
Один ZIP содержит оба варианта, экспортёр выберет нужный.

Экспортёр и правила выбора библиотеки:
[platform/iphone/export/export.cpp](platform/iphone/export/export.cpp).

## Локальная сборка

Нужны macOS, полный Xcode с iOS SDK и Python 3.12. Для воспроизведения CI
используйте Xcode 26.3. Сборка не требует сертификата или provisioning profile;
для установки и публикации самой игры действуют настройки её Xcode-проекта.

```bash
export DEVELOPER_DIR=/Applications/Xcode_26.3.app/Contents/Developer
python3 -m pip install SCons==4.7.0
bash platform/iphone/tests/run_touch_tracker_tests.sh
bash misc/scripts/build_ios_xcframework.sh build device arm64
bash misc/scripts/build_ios_xcframework.sh build simulator arm64
bash misc/scripts/build_ios_xcframework.sh build simulator x86_64
bash misc/scripts/build_ios_xcframework.sh package
```

Результат находится в `bin/ios-xcframework`. Число параллельных задач можно
изменить через `IOS_BUILD_JOBS`; по умолчанию используется до четырёх.
Перед сборкой закоммитьте изменения отслеживаемых файлов: скрипт требует
чистый checkout, чтобы записанный SHA однозначно соответствовал исходникам.
Все три slices нужно собрать из одного коммита с одним Xcode.

## Проверки перед релизом игры

Автоматические C++ тесты используют production tracker, проверяя ранние и
неизвестные события, дубликаты, лимит касаний, повторное использование ID,
частичную отмену и очистку перед обратным вызовом. Objective-C++ тесты на
macOS проверяют удержание и освобождение объектов ARC. Это не полноценный
тест цепочки UIKit → InputDefault → игровая сцена на iOS.

Дополнительно [проект input_lifecycle](platform/iphone/tests/input_lifecycle)
проверяет поведение реального движка в headless-сборке. При подготовке патча
на Linux выполнены **68 проверок tracker и 90 проверок input lifecycle —
без ошибок**. Для вложенного flush до исправления получен порядок
`mouse_pressed → mouse_canceled → touch_canceled → touch_pressed` и восемь
падающих проверок. После исправления порядок стал
`mouse_pressed → touch_pressed → mouse_canceled → touch_canceled`, все 90
проверок проходят. Актуальный результат всех платформ смотрите в запуске
Actions конкретного коммита.

На физическом устройстве, желательно также на iPad 6th gen с iPadOS 17.7.9,
проверьте:

1. Холодный запуск с частыми касаниями splash/loading screen: ранние касания
   игнорируются, новое касание после старта работает.
2. Два и более пальца: отмена одного не теряет остальные, завершение каждого
   снимает его состояние.
3. Удержание кнопки или перетаскивания во время Home/Control Center/перехода
   в фон: нет ложного `pressed`/`toggled`/drop и нет залипшей мыши после возврата.
4. Многократные переходы фон/передний план, Apple Pencil при его наличии,
   используемые игрой контроллеры и нативные плагины.
5. Debug и release export, установка релизной сборки на устройство,
   отсутствие нового зависания при старте и корректный первый кадр.

Для проверки исходной crash signature нужны полный crash report и dSYM
**конечного приложения** с совпадающим UUID. Статический XCFramework не имеет
UUID собранного приложения и не заменяет его dSYM. В Xcode Archive следует
сохранить `DEBUG_INFORMATION_FORMAT=dwarf-with-dsym`. `BUILD_INFO.json` связывает
использованный движок с исходным коммитом; `.xcarchive` и dSYM связывают код с
конкретным релизом игры и адресами в crash report.
