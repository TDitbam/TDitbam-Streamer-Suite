import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite
import "../components"

// Pocket calculator. A saved name ("405 = 130,000") can be used like a number.
Item {
    id: page
    readonly property var calc: Backend.calculator
    readonly property var s: calc.state
    property var preview: ({})
    property string message
    property bool failed: false
    property bool finished: false  // the display holds a result: a digit starts anew, + - × ÷ goes on

    function refresh() { preview = input.text.trim() ? calc.preview(input.text) : ({}) }
    function addCommas(field) {
        var now = calc.group(field.text, field.cursorPosition)
        if (now.text !== field.text) {
            field.text = now.text
            field.cursorPosition = now.cursor
        }
    }
    function isSign(text) { return "+-×÷*/%)=".indexOf(text.trim()) >= 0 }
    function put(text) {
        if (finished && !isSign(text))
            input.text = ""
        finished = false
        input.insert(input.cursorPosition, text)
        addCommas(input)
        input.forceActiveFocus()
    }
    function putName(name) {
        // Two names or numbers side by side would melt into one.
        var before = finished ? "" : input.text.slice(0, input.cursorPosition)
        put((/[^\s+\-−×÷*\/%(=]$/.test(before) ? " " : "") + name)
    }
    function back() {
        finished = false
        if (input.selectedText.length)
            input.remove(input.selectionStart, input.selectionEnd)
        else if (input.cursorPosition > 0) {
            // " × " was put in by one key, so one key takes it away.
            var size = /\s[+\-×÷]\s$/.test(input.text.slice(0, input.cursorPosition)) ? 3 : 1
            input.remove(input.cursorPosition - size, input.cursorPosition)
        }
        addCommas(input)
        input.forceActiveFocus()
    }
    function clear() { input.text = ""; finished = false; message = ""; input.forceActiveFocus() }
    function run() {
        var answer = calc.calculate(input.text)
        failed = answer.error !== ""
        if (failed) {
            message = answer.error
            return
        }
        message = answer.saved ? Ui.tr("Saved:") + " " + answer.saved : ""
        input.text = answer.text
        finished = true
        input.forceActiveFocus()
    }
    function saveAs() {
        var error = calc.saveValue(nameField.text, valueField.text.trim() || input.text)
        saveNote.text = error
        if (error)
            return
        nameField.text = ""
        valueField.text = ""
        refresh()
    }

    onVisibleChanged: if (visible) input.forceActiveFocus()
    Component.onCompleted: if (visible) input.forceActiveFocus()
    Connections {
        target: page.calc
        function onStateChanged() { page.refresh() }
    }

    component Key: AppButton {
        property string put: label
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        implicitHeight: 50
        translate: false
        kind: "neutral"
        font.pixelSize: 19
        focusPolicy: Qt.NoFocus
        onClicked: page.put(put)
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        PageHeader { Layout.fillWidth: true; title: "Calculator"; subtitle: "Save a number under a name, then calculate with the name." }
        AppTabBar {
            id: tabs
            pageName: "calculator"
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 2
            Layout.bottomMargin: 10
            tabs: ["Calculate", "History"]
        }
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: tabs.currentIndex

            ScrollPage {
                RowLayout {
                    width: parent.width
                    spacing: 12
                    Card {
                        Layout.fillWidth: true
                        Layout.preferredWidth: 11
                        Layout.alignment: Qt.AlignTop
                        spacing: 10
                        Rectangle {
                            width: parent.width
                            height: 128
                            radius: 10
                            color: Theme.input
                            border.width: 1
                            border.color: input.activeFocus ? Theme.accent : Theme.border
                            TextField {
                                id: input
                                objectName: "calcInput"
                                x: 6; y: 6
                                width: parent.width - 12
                                height: 46
                                background: null
                                color: Theme.text
                                font.family: Theme.fontFamily
                                font.pixelSize: 22
                                horizontalAlignment: TextInput.AlignRight
                                maximumLength: 200
                                selectByMouse: true
                                selectionColor: Theme.accent
                                placeholderText: "405 × 50,000"
                                placeholderTextColor: "#6B7482"
                                Accessible.name: Ui.tr("Calculator")
                                onTextChanged: page.refresh()
                                onTextEdited: { page.finished = false; page.message = ""; page.addCommas(input) }
                                onAccepted: page.run()
                                Keys.onEscapePressed: page.clear()
                                Keys.onPressed: function(event) {
                                    // A new number after a result starts a new calculation.
                                    if (page.finished && event.text.length && event.text > " " && !page.isSign(event.text)
                                            && !(event.modifiers & (Qt.ControlModifier | Qt.AltModifier)) && event.key !== Qt.Key_Delete)
                                        input.text = ""
                                }
                            }
                            Text {
                                objectName: "calcShown"
                                x: 14; y: 50
                                width: parent.width - 28
                                height: 18
                                horizontalAlignment: Text.AlignRight
                                elide: Text.ElideLeft
                                textFormat: Text.PlainText
                                color: page.message && page.failed ? Theme.styleColor("danger") : Theme.styleColor("blue")
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.bodySize
                                text: page.message || page.preview.shown || ""
                            }
                            Text {
                                objectName: "calcResult"
                                x: 14; y: 72
                                width: parent.width - 28
                                height: 48
                                horizontalAlignment: Text.AlignRight
                                verticalAlignment: Text.AlignVCenter
                                textFormat: Text.PlainText
                                color: Theme.text
                                font.family: Theme.fontFamily
                                font.pixelSize: 34
                                fontSizeMode: Text.HorizontalFit
                                minimumPixelSize: 12
                                font.bold: true
                                text: page.preview.result ? (page.preview.name ? page.preview.name + " = " : "= ") + page.preview.result : ""
                            }
                        }
                        GridLayout {
                            width: parent.width
                            columns: 4
                            columnSpacing: 8
                            rowSpacing: 8
                            Key { label: "C"; kind: "danger"; onClicked: page.clear() ; put: "" }
                            Key { label: "("; }
                            Key { label: ")"; }
                            Key { label: "÷"; put: " ÷ "; kind: "cyan" }
                            Key { label: "7" }
                            Key { label: "8" }
                            Key { label: "9" }
                            Key { label: "×"; put: " × "; kind: "cyan" }
                            Key { label: "4" }
                            Key { label: "5" }
                            Key { label: "6" }
                            Key { label: "−"; put: " - "; kind: "cyan" }
                            Key { label: "1" }
                            Key { label: "2" }
                            Key { label: "3" }
                            Key { label: "+"; put: " + "; kind: "cyan" }
                            Key { label: "0" }
                            Key { label: "000" }
                            Key { label: "." }
                            Key { label: "%"; kind: "cyan" }
                        }
                        RowLayout {
                            width: parent.width
                            spacing: 8
                            AppButton { Layout.fillWidth: true; Layout.preferredWidth: 1; implicitHeight: 50; kind: "neutral"; label: "Delete last"; focusPolicy: Qt.NoFocus; onClicked: page.back() }
                            AppButton { Layout.fillWidth: true; Layout.preferredWidth: 1; implicitHeight: 50; kind: "neutral"; label: "Copy result"; focusPolicy: Qt.NoFocus
                                        enabled: !!page.preview.result; onClicked: page.calc.copy(page.preview.result) }
                            AppButton { objectName: "calcEquals"; Layout.fillWidth: true; Layout.preferredWidth: 2; implicitHeight: 50; translate: false; label: "="; font.pixelSize: 22; focusPolicy: Qt.NoFocus; onClicked: page.run() }
                        }
                    }
                    Card {
                        Layout.fillWidth: true
                        Layout.preferredWidth: 10
                        Layout.alignment: Qt.AlignTop
                        spacing: 10
                        SectionHeading { title: "Saved values"; subtitle: "Click a name to use it in the calculation. Typing 405 = 130,000 and Enter saves it too." }
                        RowLayout {
                            width: parent.width
                            spacing: 8
                            AppTextField { id: nameField; objectName: "calcName"; Layout.fillWidth: true; Layout.preferredWidth: 2; hint: "Name, e.g. 405"; maximumLength: 24; onAccepted: valueField.forceActiveFocus() }
                            Text { text: "="; color: Theme.muted; font.pixelSize: Theme.sectionSize }
                            AppTextField { id: valueField; objectName: "calcValue"; Layout.fillWidth: true; Layout.preferredWidth: 3
                                           translateHint: false
                                           hint: page.preview.result || "130,000"; onTextEdited: page.addCommas(valueField); onAccepted: page.saveAs() }
                            AppButton { objectName: "calcSave"; kind: "success"; label: "Save"; enabled: nameField.text.trim().length > 0 && (valueField.text.trim().length > 0 || !!page.preview.result); onClicked: page.saveAs() }
                        }
                        Note { id: saveNote; visible: text !== ""; style: "danger" }
                        Note { visible: !(page.s.saved || []).length; text: Ui.tr("No saved values yet.") }
                        Repeater {
                            model: page.s.saved || []
                            delegate: Rectangle {
                                id: row
                                required property var modelData
                                width: parent.width
                                height: 42
                                radius: 8
                                color: Theme.surfaceAlt
                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: 6
                                    anchors.rightMargin: 6
                                    spacing: 6
                                    AppButton { objectName: "calcUse_" + row.modelData.name; Layout.maximumWidth: 130; implicitHeight: 30; translate: false; label: row.modelData.name; focusPolicy: Qt.NoFocus
                                                onClicked: page.putName(row.modelData.name) }
                                    Text { Layout.fillWidth: true; text: "= " + row.modelData.value; textFormat: Text.PlainText; color: Theme.text
                                           font.family: Theme.fontFamily; font.pixelSize: Theme.boldSize; elide: Text.ElideRight }
                                    AppButton { implicitHeight: 30; implicitWidth: 56; kind: "neutral"; label: "Edit"
                                                onClicked: { nameField.text = row.modelData.name; valueField.text = row.modelData.value; valueField.forceActiveFocus(); valueField.selectAll() } }
                                    AppButton { implicitHeight: 30; implicitWidth: 48; kind: "ghost"; label: "Delete"; onClicked: page.calc.confirmRemove(row.modelData.name) }
                                }
                            }
                        }
                        Note { text: Ui.tr("A saved name is used instead of the number that looks the same. To use the plain number 405, type 405.0") }
                    }
                }
            }

            ScrollPage {
                Card {
                    width: parent.width
                    RowLayout {
                        width: parent.width
                        SectionHeading { Layout.fillWidth: true; title: "Last calculations"; subtitle: "The last 50. Use puts the calculation back on the display." }
                        AppButton { kind: "neutral"; label: "Clear history"; enabled: (page.s.history || []).length > 0; onClicked: page.calc.confirmClearHistory() }
                    }
                    Note { visible: !(page.s.history || []).length; text: Ui.tr("No calculations yet.") }
                    Repeater {
                        model: page.s.history || []
                        delegate: RowLayout {
                            id: line
                            required property var modelData
                            width: parent.width
                            spacing: 8
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 0
                                Text { Layout.fillWidth: true; text: line.modelData.shown; textFormat: Text.PlainText; color: Theme.muted; font.family: Theme.fontFamily; font.pixelSize: Theme.smallSize; elide: Text.ElideRight }
                                Text { Layout.fillWidth: true; text: "= " + line.modelData.result; textFormat: Text.PlainText; color: Theme.text; font.family: Theme.fontFamily; font.pixelSize: Theme.sectionSize; font.bold: true; elide: Text.ElideRight }
                            }
                            AppButton { implicitHeight: 32; kind: "neutral"; label: "Use"; onClicked: { page.clear(); input.text = line.modelData.text; tabs.currentIndex = 0; input.forceActiveFocus() } }
                            AppButton { implicitHeight: 32; kind: "neutral"; label: "Copy result"; onClicked: page.calc.copy(line.modelData.result) }
                        }
                    }
                }
            }
        }
    }
}
