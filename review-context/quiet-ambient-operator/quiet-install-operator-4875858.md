# Тихая установка на Odroid: один операторский запуск

**Статус: подготовлен черновик, запусков не было.** Отдельный manifest pins пока
имеет state prepared-unreleased; runner завершится до service actions. Координатор
связывает metadata только после CLEAN verdict установщика и самого runner.

## Подготовка координатора

- Принять окончательный native review helper и сохранить `deploy-reviewed-ambient.py`
  в существующем ambient stage.
- Подготовить `install-plan.final.json` со state `reviewed-green-ci`, commit
  `4875858e06c70b2c5969b9b6252ae8b8014ed167` и настоящими CI receipts. Состав —
  согласованные 15 Odroid targets; entry представлен только scoped postimage.
- На основе `quiet-install-release-pins.template.json` подготовить отдельный
  `release-pins.final.json`: точные SHA runner, принятого helper и final plan;
  state reviewed-green-ci; настоящие native review receipts. Код runner не менять.
  Зафиксировать SHA256 pins manifest и передать его в команду запуска.
- Скопировать принятый runner и pins manifest в ambient stage, owner ultra, mode0600.
  Все runtime writes остаются внутри двух уже утверждённых helpers.

Ambient stage:
`/home/ultra/.local/state/ambient-release-4875858-20261206-b6ckfpg1`

YouTube stage:
`/home/ultra/.local/state/youtube-search-reviewed-D-20261206-z86ziq9g`

Root подтвердил actual layout: 15 candidate files находятся в
`<ambient-stage>/install-files`, именно этот путь передаёт runner.
B helper, его spec и ZIP уже закреплены своими утверждёнными SHA. Изменение state
плана не заменяет обязательный review или CI.

## Команда для оператора

После завершения подготовки выполнить в обычном терминале Ubuntu:

```sh
ssh -t odroidn2 'python3 /home/ultra/.local/state/ambient-release-4875858-20261206-b6ckfpg1/quiet-install-operator-4875858.py --release-pins /home/ultra/.local/state/ambient-release-4875858-20261206-b6ckfpg1/release-pins.final.json --release-pins-sha256 FINAL_PINS_SHA256'
```

Координатор заменяет `FINAL_PINS_SHA256` настоящим хешем, прежде чем передать команду.
Путь приватного журнала `/tmp/ambient-release-operator-*.log` печатается на старте,
при успехе и ошибке; журнал создаётся автоматически с mode0600. Он содержит этапы,
время, безопасные labels, hashes и exit codes, без credentials. Ошибки содержат
имя операции, unit/file/endpoint и безопасные errno/HTTP status/CLI diagnostics.

Пароль запрашивает отдельная штатная `sudo -v`; вводить его непосредственно
в терминале, без отправки в чат. После неё повторяется свежая проверка состояния.
Runner работает как UID/GID1000; `sudo -n systemctl stop/start ha-host-actions.service`
не могут открыть новый prompt. При истёкшей авторизации будет обычная ошибка
и recovery handoff. Других privileged resource actions нет.

## Что произойдёт

До stop проверяются exact hashes, финальный state плана, source/preimage checks
обоих helpers и активный bridge. Свежие read-only проверки требуют projector OFF,
Kodi inactive или failed с PID0 и без отдельного `kodi.bin`, отсутствия fireplace
owner и активных media admissions/deliveries. Читаются HA projector state,
`GET /kodi/status`, native systemd status и существующие ownership records.

`last_power_intent=null` после независимого перезапуска HA допускается при actual
projector OFF, отсутствии power sync target/error и стабильной revision. ON либо
смена revision прерывает операцию. Используются только уже provisioned `ha-token`
и host `token`, в памяти, без печати credentials.

После отдельного ручного sudo prompt runner повторяет OFF/no-owner guard
**до noninteractive stop**, затем подтверждает stop и повторяет guard до первой
записи runtime. Сравниваются и power revision, и presence/digest media-intent;
содержимое ownership records не печатается и не изменяется. Затем вызываются ambient install
и YouTube apply, оба как UID1000. Runtime файлы записывают только эти helpers.

До start сверяются hashes, modes и owner всех 15 ambient targets и выполняется
штатный B `verify-after`. После новой проверки OFF/no-owner разрешается start
bridge. Для Type=simple предусмотрено ограниченное ожидание HTTP listener;
на каждом повторе проверяются тот же process и неизменный OFF intent. Ошибка unit,
его restart, ошибка HTTP и новый intent не скрываются ожиданием. Затем ещё раз
проверяется OFF-состояние.
Kodi и проектор не запускаются. HA reload/config API, Home CLI и native playback
acceptance остаются отдельными шагами координатора.

## При ошибке

Runner печатает фазу, точный ambient backup, точный YouTube operation backup из
`prepared`/`applied` и private operation log. **Автоматического restart и общего
rollback нет.** При прерывании или ошибке вывода runner сначала дочитывает receipts
и дожидается завершения уже запущенного helper и его собственной cleanup, затем
передаёт recovery координатору. Он не запускает helper повторно и не посылает kill. Если stop был запрошен, его фактический результат проверяет
координатор: ошибка sudo не означает, что service успел остановиться.

Не запускать runner повторно и не выбирать «самую новую» backup directory.
Оператору не нужно сохранять или копировать вывод: координатор сам читает
автоматический журнал, содержащий точные пути. Он проверяет journals и состояние обоих
наборов, включая возможный автоматический rollback отдельного helper.
При необходимости восстановление выполняется только соответствующим helper:

```sh
python3 /home/ultra/.local/state/youtube-search-reviewed-D-20261206-z86ziq9g/activate_search_sections.py rollback --spec /home/ultra/.local/state/youtube-search-reviewed-D-20261206-z86ziq9g/activation-manifest.json --spec-sha256 409c56e90aa5b354b3a95fa5a8be399f3b8a53e8986604184778f482dda6b299 --backup EXACT_YOUTUBE_BACKUP_FROM_THIS_OPERATION
```

```sh
python3 /home/ultra/.local/state/ambient-release-4875858-20261206-b6ckfpg1/deploy-reviewed-ambient.py rollback --home /home/ultra --backup EXACT_AMBIENT_BACKUP_FROM_THIS_OPERATION
```

Эти команды — для координатора, как ultra, без sudo. Перед start требуется полный
readback согласованного исходного либо нового состояния **обоих** наборов и свежая
проверка OFF/no-owner. Ambient `verify` проверяет исходные preimages, поэтому для
установленных postimages runner отдельно читает hashes и metadata. EXIT trap с
безусловным start отсутствует.

## Проверка подготовки

Прочитаны настоящие CLI/spec contracts, исходники native status и ownership.
Выполнен только `ast.parse` текста runner. Независимый native static review
подготовлен в отдельном rig worktree; его результат ещё не принят. Сам runner,
helpers, live guards, service actions и runtime writes не исполнялись.
