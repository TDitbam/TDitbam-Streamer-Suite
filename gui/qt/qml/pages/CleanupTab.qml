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
            SectionHeading { Layout.fillWidth: true; title: "Cleanup Schedule"; subtitle: "Automatic cleanup uses the interval below while Optimizer is running." }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                AppSwitch { label: "Auto Junk Cleanup"; checked: !!tab.s.auto_cleanup
                            onToggled: tab.opt.setAndSave("auto_cleanup", checked) }
                Text { Layout.leftMargin: 10; text: Ui.tr("Interval (min):"); color: Theme.muted; font.pixelSize: Theme.smallSize }
                AppTextField { Layout.preferredWidth: 78; text: tab.s.cleanup_interval || ""; validator: IntValidator { bottom: 1 }
                               onTextEdited: tab.opt.set("cleanup_interval", text) }
                AppButton { label: "Apply"; onClicked: tab.opt.save() }
                Item { Layout.fillWidth: true }
                AppButton { implicitWidth: 230; kind: "danger"; label: "SCAN & CLEAN JUNK"
                            enabled: !tab.s.cleanup_running; onClicked: tab.opt.runCleanup() }
            }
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
