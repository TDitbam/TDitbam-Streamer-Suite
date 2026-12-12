import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite
import "../components"

Item {
    id: page
    readonly property var opt: Backend.optimizer
    readonly property var s: opt.state

    ColumnLayout {
        anchors.fill: parent
        spacing: 10
        PageHeader { Layout.fillWidth: true; title: "Cleanup"; subtitle: "Remove temporary files manually or on a recurring schedule." }
        Card {
            Layout.fillWidth: true
            Layout.leftMargin: Theme.pagePad
            Layout.rightMargin: Theme.pagePad
            SectionHeading { title: "Cleanup Schedule"; subtitle: "Automatic cleanup uses the interval below while Optimizer is running." }
            Row {
                spacing: 8
                AppSwitch { anchors.verticalCenter: parent.verticalCenter; label: "Auto Junk Cleanup"; checked: !!page.s.auto_cleanup
                            onToggled: page.opt.setAndSave("auto_cleanup", checked) }
                Item { width: 10; height: 1 }
                Text { anchors.verticalCenter: parent.verticalCenter; text: Ui.tr("Interval (min):"); color: Theme.muted; font.pixelSize: Theme.smallSize }
                AppTextField { id: interval; width: 78; text: page.s.cleanup_interval || ""; validator: IntValidator { bottom: 1 }
                               onTextEdited: page.opt.set("cleanup_interval", text) }
                AppButton { label: "Apply"; onClicked: page.opt.save() }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: Theme.pagePad
            Layout.rightMargin: Theme.pagePad
            Note { Layout.fillWidth: true; text: Ui.tr("Review cleanup progress and recovered space below.") }
            AppButton { implicitWidth: 230; implicitHeight: 42; kind: "danger"; label: "SCAN & CLEAN JUNK"
                        enabled: !page.s.cleanup_running; onClicked: page.opt.runCleanup() }
        }
        Card {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: Theme.pagePad
            Layout.rightMargin: Theme.pagePad
            Layout.bottomMargin: 16
            padding: 10
            RowLayout {
                width: parent.width
                Text { Layout.fillWidth: true; text: Ui.tr("Cleanup Results"); color: Theme.text; font.bold: true; font.pixelSize: Theme.sectionSize }
                AppButton { kind: "ghost"; label: "Clear"; implicitHeight: 28; onClicked: page.opt.clearCleanupLog() }
            }
            LogView {
                width: parent.width
                height: Math.max(120, parent.parent.height - 70)
                model: page.opt.cleanupLog
                onClearRequested: page.opt.clearCleanupLog()
            }
        }
    }
}
