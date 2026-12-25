import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite
import "../components"

// Optimizer > Cleanup: remove temporary files now or on a schedule.
ColumnLayout {
    id: tab
    readonly property var opt: Backend.optimizer
    readonly property var s: opt.state
    readonly property var plan: Backend.cleanupSchedule
    readonly property var p: plan.state
    readonly property var ram: Backend.ramCleanup
    readonly property var r: ram.state
    onVisibleChanged: if (visible) { plan.refresh(); ram.refresh() }
    spacing: 8

    Rectangle {
        Layout.fillWidth: true
        color: Theme.surfaceAlt
        radius: Theme.radiusSmall
        implicitHeight: schedule.implicitHeight + 24
        ColumnLayout {
            id: schedule
            anchors.fill: parent
            anchors.margins: 12
            spacing: 8
            SectionHeading { Layout.fillWidth: true; title: "Cleanup Schedule"; subtitle: "Runs in the background through Windows Task Scheduler, also when Streamer Suite is closed." }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppSwitch { label: "Auto Junk Cleanup"; checked: !!tab.p.enabled; enabled: !tab.p.busy
                            onToggled: tab.plan.setEnabled(checked) }
                Item { Layout.fillWidth: true }
                AppButton { implicitWidth: 230; kind: "danger"; label: "SCAN & CLEAN JUNK"
                            enabled: !tab.s.cleanup_running; onClicked: tab.opt.runCleanup() }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Text { text: Ui.tr("Repeat"); color: Theme.text; font.bold: true; font.pixelSize: Theme.bodySize }
                AppComboBox { implicitWidth: 180; items: tab.p.modes || []; currentKey: tab.p.mode
                              onPicked: function(key) { tab.plan.set("mode", key) } }
                AppComboBox { visible: tab.p.mode === "hours"; implicitWidth: 150; items: tab.p.hours_items || []; currentKey: tab.p.hours
                              onPicked: function(key) { tab.plan.set("hours", key) } }
                AppComboBox { visible: tab.p.mode !== "hours"; implicitWidth: 80; items: tab.p.hour_items || []; currentKey: tab.p.hour
                              onPicked: function(key) { tab.plan.set("hour", key) } }
                Text { visible: tab.p.mode !== "hours"; text: ":"; color: Theme.text; font.bold: true }
                AppComboBox { visible: tab.p.mode !== "hours"; implicitWidth: 80; items: tab.p.minute_items || []; currentKey: tab.p.minute
                              onPicked: function(key) { tab.plan.set("minute", key) } }
                AppCheckBox { Layout.leftMargin: 8; Layout.fillWidth: true; label: "Skip while a game is running"; checked: !!tab.p.skip_game
                              onToggled: tab.plan.set("skip_game", checked) }
                AppButton { kind: "success"; label: "Save & Apply"; enabled: !!tab.p.changed && !tab.p.busy; onClicked: tab.plan.save() }
            }
            Flow {
                visible: tab.p.mode === "weekly"
                Layout.fillWidth: true
                spacing: 10
                Repeater {
                    model: tab.p.days || []
                    delegate: AppCheckBox {
                        required property var modelData
                        translate: false
                        label: modelData.label
                        checked: modelData.on
                        onToggled: tab.plan.setDay(modelData.key, checked)
                    }
                }
            }
            Note { Layout.fillWidth: true; text: tab.p.status || ""; style: tab.p.status_style || "muted" }
            Note { Layout.fillWidth: true; visible: text !== ""; text: tab.p.message || ""; style: tab.p.message_style || "muted" }
            Note { Layout.fillWidth: true; visible: text !== ""; text: tab.p.last || "" }
            Note { Layout.fillWidth: true; text: tab.p.graphics || "" }
        }
    }
    Rectangle {
        Layout.fillWidth: true
        color: Theme.surfaceAlt
        radius: Theme.radiusSmall
        implicitHeight: ramColumn.implicitHeight + 24
        ColumnLayout {
            id: ramColumn
            anchors.fill: parent
            anchors.margins: 12
            spacing: 6
            RowLayout {
                Layout.fillWidth: true
                AppSwitch { label: "Clear cached RAM every hour"; checked: !!tab.r.enabled; enabled: !tab.r.busy
                            onToggled: tab.ram.setEnabled(checked) }
                Item { Layout.fillWidth: true }
                AppButton { implicitWidth: 230; kind: "neutral"; label: "Clear cached RAM now"; enabled: !tab.r.busy; onClicked: tab.ram.clearNow() }
            }
            Note { Layout.fillWidth: true; text: Ui.tr("Empties the standby list, like RAMMap, also while a game is running. Memory in use by open programs is not touched.") }
            Note { Layout.fillWidth: true; visible: text !== ""; text: tab.r.message || ""; style: tab.r.message_style || "muted" }
            Note { Layout.fillWidth: true; visible: text !== ""; text: tab.r.last || "" }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        Text { text: Ui.tr("Cleanup Results"); color: Theme.text; font.bold: true; font.pixelSize: Theme.sectionSize }
        Note { Layout.fillWidth: true; text: Ui.tr("Review cleanup progress and recovered space below.") }
        AppButton { kind: "ghost"; label: "Clear"; implicitHeight: 28; onClicked: tab.opt.clearCleanupLog() }
    }
    LogView {
        Layout.fillWidth: true
        Layout.fillHeight: true
        model: tab.opt.cleanupLog
        onClearRequested: tab.opt.clearCleanupLog()
    }
}
