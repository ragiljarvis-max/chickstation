set LUPDATE=..\..\dep\msvc\qt\6.1.0\msvc2019_64\bin\lupdate.exe ./ ../core/ ../frontend-common/ -tr-function-alias translate+=TranslateString -tr-function-alias translate+=TranslateStdString -tr-function-alias QT_TRANSLATE_NOOP+=TRANSLATABLE

%LUPDATE% -ts translations\chickstation-qt_de.ts
%LUPDATE% -ts translations\chickstation-qt_es.ts
%LUPDATE% -ts translations\chickstation-qt_fr.ts
%LUPDATE% -ts translations\chickstation-qt_he.ts
%LUPDATE% -ts translations\chickstation-qt_it.ts
%LUPDATE% -ts translations\chickstation-qt_ja.ts
%LUPDATE% -ts translations\chickstation-qt_nl.ts
%LUPDATE% -ts translations\chickstation-qt_pl.ts
%LUPDATE% -ts translations\chickstation-qt_pt-br.ts
%LUPDATE% -ts translations\chickstation-qt_pt-pt.ts
%LUPDATE% -ts translations\chickstation-qt_ru.ts
%LUPDATE% -ts translations\chickstation-qt_tr.ts
%LUPDATE% -ts translations\chickstation-qt_zh-cn.ts
pause
