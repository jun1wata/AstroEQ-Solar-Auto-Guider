# RA PEC 試験機能

インストーラーのサービスは「--pec-mode active」で起動します。手動起動時のデフォルトはoffです。
「--pec-mode shadow」は予測を記録するだけで、予測補正・RA引き戻しは動作しません。
モーターを動かす前に、太陽観測用フィルター・機材の可動範囲・ケーブルの余裕を確認。

- AstroEQ: RA軸の a1（軸1周のステップ数）と s1（ウォーム1周のステップ数）から周期を計算。太陽時追尾では 86400 × s1 / a1 秒。
- 180歯相当なら480秒。1周目で25%、2周目で35%、3周目で50%の予測成分を通常のRA補正に加算。検証に通らなければ予測を外し、通常補正で再学習。
- 実測RA誤差が15秒角以上で続くと引き戻しを優先。8秒角未満で解除。3回連続で改善がない場合はOLED右上とログに警告のみ。補正は継続。
- Sky-Watcherの周期自動取得は未実装。

## 実機確認
1. 変更前の通常ガイドと試験版で、同じ赤道儀、機材、感度、補正間隔で記録。
2. ガイド開始時刻、a1・s1、算出周期、PEC段階1/2/3の遷移、および旧設定への復帰を確認。
3. 学習完了後、通常ガイドとPEC版で各3周期以上記録し、主望遠鏡側のウォーム周期成分、全体RMS、最大残差、短周期の揺れを比較。

ログイベント: PEC_MODEL、PEC_APPLY_PLAN、RA_GUARD_ENTER、RA_GUARD_WARN、RA_GUARD_EXIT、RA_GUARD_PULSE。

## 次期版仕様：Sky-WatcherのRA周期誤差補正（PE補正／PEC）

下表を次期版のPE補正対応対象とする。赤道儀モードのRA軸が対象。現行試験版の対応表ではなく、各機種の実機でのPE補正確認は別途行う。

| 対象機種・系列 | モーター応答の機種コード | RAウォームホイール | 太陽追尾時の公称周期 |
|---|---|---:|---:|
| EQ3 GOTO／GOTO-W | 0x03 | 130歯 | 664.6秒 |
| AZ-EQ5 GT | 0x06 | 135歯 | 640秒 |
| AZ-GTi（赤道儀モード） | 0xA5 | 144歯相当（EQMOD設定値から算出） | 600秒 |
| EQ5 GOTO／GOTO-W | 0x02、0x31 | 144歯 | 600秒 |
| Star Adventurer GTi | 0x0C | 180歯 | 480秒 |
| EQ6 Pro SynScan／NEQ6 Pro SynScan（旧型） | 0x00、0x24（EQ6系列） | 180歯 | 480秒 |
| EQ6-R | 0x23 | 180歯 | 480秒 |
| AZ-EQ6 Pro | 0x05、0x22 | 180歯 | 480秒 |
| CQ350 Pro | 0x25 | 308歯 | 280.5秒 |

- 初期接続時にモーター基板へ :e1 を照会する。ファームウェアのバージョン番号だけでは判定しない。機種コードは機種系列の判定に用い、付属品違いや設置モードまで特定したとはみなさない。
- RA・DECの軸1回転あたりのカウント数（CPR）は従来どおり接続機材から読み取る。CPRは固定値に置き換えず、機種コードと実機のCPRが確認済みの組み合わせに一致したときだけ、機種別の公称ウォーム周期を初期値として使用する。
- 公称周期は太陽追尾（軸1回転を86,400秒とする）で算出する。周期の実測値ではない。位相はガイドデータから学習する。
- 対象外、機種不明、CPR未確認・不一致、または学習の検証不合格では、予測補正のみを使わず通常のオートガイドを継続する。HEQ5-R Pro・EQM-35 ProおよびEQ8系（EQ8 GOTO・EQ8-R Pro・EQ8-RH Pro）は、次期版のPE補正対象に含めない。AstroEQの周期読み出し方式、RAの15秒角／8秒角制御と RA WARN は変更しない。
- AZ-GTiは接続・GoTo・通常オートガイドを2026年12月22日に実機確認済み。予測PE補正の実機検証とは区別する。

資料：[INDI EQModのモーター基板コード対応表](https://github.com/indilib/indi-3rdparty/blob/master/indi-eqmod/skywatcher.cpp#L484-L575)、[EQMODの歯数・ギア設定](https://eq-mod.sourceforge.net/prerequisites.html)、[Star Adventurer GTi](https://www.skywatcher.jp/product/equatorial_pedestal/staradventure.html)、[CQ350 Pro](https://www.skywatcher.com/product/cq350/)。
