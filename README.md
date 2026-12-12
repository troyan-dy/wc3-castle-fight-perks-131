<p align="center">
  <img src="docs/media/banner.svg" width="100%" alt="Castle Fight · Perks Edition">
</p>

<p align="center">
  <a href="https://github.com/troyan-dy/wc3-castle-fight-perks-131/releases/latest"><img alt="Последний релиз" src="https://img.shields.io/github/v/release/troyan-dy/wc3-castle-fight-perks-131?label=release&amp;color=93652d&amp;style=flat-square"></a>
  <img alt="Warcraft III 1.31.1" src="https://img.shields.io/badge/Warcraft_III-1.31.1-266487?style=flat-square">
  <a href="docs/PERKS.md"><img alt="76 перков" src="https://img.shields.io/badge/Perks-76-754799?style=flat-square"></a>
  <a href="https://github.com/troyan-dy/wc3-castle-fight-perks-131/actions/workflows/test.yml"><img src="https://github.com/troyan-dy/wc3-castle-fight-perks-131/actions/workflows/test.yml/badge.svg?branch=main" alt="Проверки на Windows и Ubuntu"></a>
</p>

<p align="center">
  <strong><a href="https://github.com/troyan-dy/wc3-castle-fight-perks-131/releases/download/v1.1.7/CastleFight_Perks_131_v1.1.7.w3x">Скачать карту v1.1.7 · 65,8 МБ</a></strong>
  &nbsp; · &nbsp; <a href="docs/PLAY.md">Как играть</a>
  &nbsp; · &nbsp; <a href="docs/PERKS.md">Все 76 перков</a>
  &nbsp; · &nbsp; <a href="docs/BUILD.md">Сборка</a>
</p>

В **Castle Fight: Perks Edition** две команды защищают свои замки на противоположных концах поля. Ты выбираешь здания, строишь базу и усиливаешь армию одним перком на раунд. Войска сами выходят из зданий и идут в бой. Чтобы выиграть раунд, разрушь вражеский замок.

| [![Выбор между тремя перками](docs/media/perks.webp)](docs/PLAY.md#как-выбрать-перк) | [![Сражение у прохода в матче 3 на 3](docs/media/battle.webp)](docs/PLAY.md#строительство) |
| :---: | :---: |
| **Драфт** · Выбери перк под свою армию | **Бой 3×3** · Посмотри, кто держит линию |

## Быстрый старт

1. Скачай файл **`.w3x`** из [последнего релиза](https://github.com/troyan-dy/wc3-castle-fight-perks-131/releases/latest) и положи его в `Документы\Warcraft III\Maps\Download\`.
2. В **Warcraft III 1.31.1** создай пользовательскую игру на карте **Castle Fight: Perks 1.31**. Для первой партии займи красный слот.
3. На экране **Ultimate Draft** открой чат клавишей `Enter`. Отправь `-rr1`, затем отдельным сообщением `-fill1`. Получится матч до первой победы против одного бота. Для игры 3×3 вместо `-fill1` введи `-fill3`.
4. Нажми **I'm ready**. На голосовании выбери **SKIP BANS**, если хочешь сразу перейти к выбору зданий. Кнопка **Pick** забирает весь набор в колонке.
5. После драфта выдели **Race Builder** у замка и построй первое здание, выпускающее бойцов. Проследи за первой волной, прежде чем выбрать следующее улучшение.

[Первый матч по шагам](docs/PLAY.md) · [Команды чата](docs/PLAY.md#команды) · [Как определяется победитель](docs/PLAY.md#победа)

## Какой перк взять

За один раунд можно взять один перк. Его ценность зависит от того, кого выпускают твои здания и с кем сражается армия.

| Ситуация | Перк | Что он даёт |
| --- | --- | --- |
| Передняя линия гибнет слишком быстро | **Bulwark March** | +60% здоровья в обмен на 10% скорости движения. |
| У врага много летающих бойцов | **Skyfire Pact** | Вооружённые наземные бойцы начинают стрелять по воздуху. С пятой минуты выстрелы рикошетят. |
| Строишь несколько одинаковых зданий | **Speedy Greedy** | За каждую копию после первой новые бойцы получают +15% скорости атаки и +5% скорости движения. |
| Хочешь усилить оборону и доход | **Tower Doctrine** | Первая атакующая башня даёт +7 золота за выплату, вторая ещё +6. Семь башен дают +28. |

**[Открыть справочник всех 76 перков](docs/PERKS.md)** · [Экономика](docs/PERKS.md#экономика) · [Магия](docs/PERKS.md#магия-и-мана) · [Легендарные бойцы](docs/PERKS.md#легендарные-бойцы-и-фракции)

## Когда спасать замок

![Наступление в матче 3 на 3. У обеих команд ещё по три Rescue Strike](docs/media/push.webp)

На отметке 02:07 у обеих команд по три **Rescue Strike**. Через 21 секунду игрок East одним ударом уничтожит 18 бойцов. Если оба замка простоят до конца раунда, преимущество получит команда, которая сохранила больше таких ударов.

[Посмотреть результат удара и правила тайм-аута](docs/PLAY.md#rescue-strike)

## О версии

Неофициальная адаптация **Castle Fight: Perks Edition v10.23** для Warcraft III 1.31.1. В [версии 1.1.7](https://github.com/troyan-dy/wc3-castle-fight-perks-131/releases/tag/v1.1.7) на тестовом ПК медианное время от запуска игры до кнопки **I'm ready** сократилось с 31,08 до 16,76 секунды. [Условия замеров](DECISION_LOG.md#v117-performance-verification).

В клиенте 1.31.1 некоторые эффекты, меняющие перезарядку способностей, могут отличаться от Reforged. Для игры достаточно файла карты. Исходная карта v10.23 и Python нужны только для сборки.

[Сборка и совместимость](docs/BUILD.md) · [История версий](CHANGELOG.md) · [Сообщить об ошибке](https://github.com/troyan-dy/wc3-castle-fight-perks-131/issues/new)

Инструменты сборки и тесты распространяются по [лицензии MIT](LICENSE). Права на исходную карту и игровые материалы принадлежат их авторам и Blizzard Entertainment.
