import QtQuick
import QtQuick.Layouts

// Form and rows of a TimeListController (Windows Tools > Scheduler, Reminders).
Column {
    id: list
    required property var controller
    readonly property var s: controller.state
    property string newTitle
    property string editTitle
    property string timeTitle
    property bool withText: false  // each entry also has a text to speak
    width: parent ? parent.width : implicitWidth
    spacing: 10

    // Add / edit form: nothing reaches Windows before Save.
    Card {
        visible: !!list.s.editing
        width: parent.width
        spacing: 12
        border.color: Theme.accent
        SectionHeading { width: parent.width; title: list.s.is_new ? list.newTitle : list.editTitle }
        RowLayout {
            visible: list.withText
            width: parent.width
            spacing: 8
            Text { Layout.preferredWidth: 110; text: Ui.tr("Reminder text"); color: Theme.text; font.bold: true; font.pixelSize: Theme.bodySize }
            AppTextField { Layout.fillWidth: true; hint: "e.g. drink water"; maximumLength: 200; text: list.s.text || ""
                           onTextEdited: list.controller.set("text", text); onAccepted: list.controller.save() }
        }
        RowLayout {
            width: parent.width
            spacing: 8
            Text { Layout.preferredWidth: 110; text: Ui.tr(list.timeTitle); color: Theme.text; font.bold: true; font.pixelSize: Theme.bodySize }
            AppComboBox { implicitWidth: 80; items: list.s.hours || []; currentKey: list.s.hour
                          onPicked: function(key) { list.controller.set("hour", key) } }
            Text { text: ":"; color: Theme.text; font.bold: true }
            AppComboBox { implicitWidth: 80; items: list.s.minutes || []; currentKey: list.s.minute
                          onPicked: function(key) { list.controller.set("minute", key) } }
            Text { Layout.fillWidth: true; text: Ui.tr("24-hour clock"); color: Theme.muted; font.pixelSize: Theme.smallSize }
        }
        RowLayout {
            width: parent.width
            spacing: 8
            Text { Layout.preferredWidth: 110; text: Ui.tr("Repeat"); color: Theme.text; font.bold: true; font.pixelSize: Theme.bodySize }
            AppComboBox { implicitWidth: 200; items: list.s.modes || []; currentKey: list.s.mode
                          onPicked: function(key) { list.controller.set("mode", key) } }
            AppComboBox { visible: list.s.mode === "once"; implicitWidth: 220; items: list.s.dates || []; currentKey: list.s.date
                          onPicked: function(key) { list.controller.set("date", key) } }
            Item { Layout.fillWidth: true }
        }
        RowLayout {
            visible: list.withText
            width: parent.width
            spacing: 8
            Text { Layout.preferredWidth: 110; text: Ui.tr("Remind again"); color: Theme.text; font.bold: true; font.pixelSize: Theme.bodySize }
            AppComboBox { implicitWidth: 200; items: list.s.every_items || []; currentKey: list.s.every
                          onPicked: function(key) { list.controller.set("every", key) } }
            AppComboBox { visible: list.s.every !== "0"; implicitWidth: 220; items: list.s.duration_items || []; currentKey: list.s.duration
                          onPicked: function(key) { list.controller.set("duration", key) } }
            Item { Layout.fillWidth: true }
        }
        Flow {
            visible: list.s.mode === "weekly"
            width: parent.width
            spacing: 10
            Repeater {
                model: list.s.days || []
                delegate: AppCheckBox {
                    required property var modelData
                    translate: false
                    label: modelData.label
                    checked: modelData.on
                    onToggled: list.controller.setDay(modelData.key, checked)
                }
            }
        }
        RowLayout {
            width: parent.width
            spacing: 8
            Item { Layout.fillWidth: true }
            AppButton { kind: "neutral"; label: "Cancel"; enabled: !list.s.busy; onClicked: list.controller.cancelEdit() }
            AppButton { kind: "success"; label: "Save & Apply"; enabled: !list.s.busy; onClicked: list.controller.save() }
        }
    }

    Repeater {
        model: list.s.items || []
        delegate: Rectangle {
            id: timeRow
            required property int index
            required property var modelData
            width: parent.width
            height: 56
            color: Theme.surfaceAlt
            radius: Theme.radiusSmall
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 14
                anchors.rightMargin: 14
                spacing: 12
                AppSwitch { checked: timeRow.modelData.enabled; enabled: !list.s.busy
                            onToggled: list.controller.setEnabled(timeRow.index, checked) }
                Text { text: timeRow.modelData.time; color: timeRow.modelData.enabled ? Theme.text : Theme.muted
                       font.bold: true; font.pixelSize: Theme.sectionSize }
                Text { Layout.fillWidth: true; text: (list.withText ? timeRow.modelData.text + "  ·  " : "") + timeRow.modelData.repeat; textFormat: Text.PlainText; color: timeRow.modelData.enabled ? Theme.text : Theme.muted
                       font.pixelSize: Theme.bodySize; elide: Text.ElideRight }
                AppButton { visible: list.withText; kind: "neutral"; label: "Listen"; implicitHeight: 30; onClicked: list.controller.listen(timeRow.index) }
                AppButton { kind: "neutral"; label: "Edit"; implicitHeight: 30; enabled: !list.s.busy; onClicked: list.controller.edit(timeRow.index) }
                AppButton { kind: "danger"; label: "Remove"; implicitHeight: 30; enabled: !list.s.busy; onClicked: list.controller.remove(timeRow.index) }
            }
        }
    }
}
