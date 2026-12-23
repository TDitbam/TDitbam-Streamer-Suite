import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite
import "../components"

Item {
    id: page
    readonly property var timer: Backend.shutdownTimer
    readonly property var t: timer.state
    readonly property var wt: Backend.windowsTools
    readonly property var w: wt.state
    onVisibleChanged: if (visible) timer.refresh()

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        PageHeader { Layout.fillWidth: true; title: "Windows System Tools"; subtitle: "Manage scheduled actions and Windows applications in one place." }
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: Theme.pagePad
            Layout.rightMargin: Theme.pagePad
            Layout.bottomMargin: 16
            color: Theme.surface
            radius: Theme.radius
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 10
                AppTabBar { id: tabs; Layout.alignment: Qt.AlignHCenter; tabs: ["Scheduler", "WinGet Manager", "Scripts"] }
                StackLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: tabs.currentIndex

                    // ------------------------------------------- scheduler
                    ScrollPage {
                        Card {
                            width: parent.width
                            spacing: 12
                            RowLayout {
                                width: parent.width
                                SectionHeading { Layout.fillWidth: true; title: "Auto Shutdown Scheduler"; subtitle: "Add as many times as you need: every day, on chosen days, or once on a date." }
                                AppButton { label: "+ Add time"; enabled: !!page.t.can_add && !page.t.editing && !page.t.busy; onClicked: page.timer.add() }
                            }
                            Note { font.pixelSize: Theme.bodySize; text: page.t.status || ""; style: page.t.status_style || "muted" }
                            Note { visible: text !== ""; text: page.t.message || ""; style: page.t.message_style || "muted" }
                        }

                        // Add / edit form: nothing reaches Windows before Save.
                        Card {
                            visible: !!page.t.editing
                            width: parent.width
                            spacing: 12
                            border.color: Theme.accent
                            SectionHeading { width: parent.width; title: page.t.is_new ? "New shutdown time" : "Edit shutdown time" }
                            RowLayout {
                                width: parent.width
                                spacing: 8
                                Text { Layout.preferredWidth: 110; text: Ui.tr("Shutdown time"); color: Theme.text; font.bold: true; font.pixelSize: Theme.bodySize }
                                AppComboBox { implicitWidth: 80; items: page.t.hours || []; currentKey: page.t.hour
                                              onPicked: function(key) { page.timer.set("hour", key) } }
                                Text { text: ":"; color: Theme.text; font.bold: true }
                                AppComboBox { implicitWidth: 80; items: page.t.minutes || []; currentKey: page.t.minute
                                              onPicked: function(key) { page.timer.set("minute", key) } }
                                Text { Layout.fillWidth: true; text: Ui.tr("24-hour clock"); color: Theme.muted; font.pixelSize: Theme.smallSize }
                            }
                            RowLayout {
                                width: parent.width
                                spacing: 8
                                Text { Layout.preferredWidth: 110; text: Ui.tr("Repeat"); color: Theme.text; font.bold: true; font.pixelSize: Theme.bodySize }
                                AppComboBox { implicitWidth: 200; items: page.t.modes || []; currentKey: page.t.mode
                                              onPicked: function(key) { page.timer.set("mode", key) } }
                                AppComboBox { visible: page.t.mode === "once"; implicitWidth: 220; items: page.t.dates || []; currentKey: page.t.date
                                              onPicked: function(key) { page.timer.set("date", key) } }
                                Item { Layout.fillWidth: true }
                            }
                            Flow {
                                visible: page.t.mode === "weekly"
                                width: parent.width
                                spacing: 10
                                Repeater {
                                    model: page.t.days || []
                                    delegate: AppCheckBox {
                                        required property var modelData
                                        translate: false
                                        label: modelData.label
                                        checked: modelData.on
                                        onToggled: page.timer.setDay(modelData.key, checked)
                                    }
                                }
                            }
                            RowLayout {
                                width: parent.width
                                spacing: 8
                                Item { Layout.fillWidth: true }
                                AppButton { kind: "neutral"; label: "Cancel"; enabled: !page.t.busy; onClicked: page.timer.cancelEdit() }
                                AppButton { kind: "success"; label: "Save & Apply"; enabled: !page.t.busy; onClicked: page.timer.save() }
                            }
                        }

                        Repeater {
                            model: page.t.items || []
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
                                    AppSwitch { checked: timeRow.modelData.enabled; enabled: !page.t.busy
                                                onToggled: page.timer.setEnabled(timeRow.index, checked) }
                                    Text { text: timeRow.modelData.time; color: timeRow.modelData.enabled ? Theme.text : Theme.muted
                                           font.bold: true; font.pixelSize: Theme.sectionSize }
                                    Text { Layout.fillWidth: true; text: timeRow.modelData.repeat; color: timeRow.modelData.enabled ? Theme.text : Theme.muted
                                           font.pixelSize: Theme.bodySize; elide: Text.ElideRight }
                                    AppButton { kind: "neutral"; label: "Edit"; implicitHeight: 30; enabled: !page.t.busy; onClicked: page.timer.edit(timeRow.index) }
                                    AppButton { kind: "danger"; label: "Remove"; implicitHeight: 30; enabled: !page.t.busy; onClicked: page.timer.remove(timeRow.index) }
                                }
                            }
                        }
                        Note { text: Ui.tr("Uses Windows Task Scheduler, so it also works when Streamer Suite is closed. Windows warns 60 seconds before it shuts down and then closes every program, saved or not. To cancel in that minute, run shutdown /a in cmd.") }
                    }

                    // ---------------------------------------------- winget
                    ColumnLayout {
                        spacing: 10
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.margins: 10
                            Layout.bottomMargin: 0
                            SectionHeading { Layout.fillWidth: true; title: "WinGet App Manager"; subtitle: "Search, install, and update Windows apps from one place." }
                            Badge { text: page.w.status || ""; style: page.w.status_style || "ready" }
                        }
                        Card {
                            Layout.fillWidth: true
                            Layout.leftMargin: 10
                            Layout.rightMargin: 10
                            GridLayout {
                                width: parent.width
                                columns: 2
                                columnSpacing: 16
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredWidth: 2
                                    Text { text: Ui.tr("Search Packages"); color: Theme.text; font.bold: true }
                                    RowLayout {
                                        AppTextField { id: searchBox; Layout.fillWidth: true; implicitHeight: 40; hint: "e.g. vscode, discord, chrome"
                                                       onAccepted: page.wt.search(text) }
                                        AppButton { implicitHeight: 40; label: "Search"; enabled: !page.w.running; onClicked: page.wt.search(searchBox.text) }
                                    }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredWidth: 1
                                    Text { text: Ui.tr("Installed Apps"); color: Theme.text; font.bold: true }
                                    AppButton { Layout.fillWidth: true; implicitHeight: 40; kind: "cyan"; label: "Upgrade All"
                                                enabled: !page.w.running; onClicked: page.wt.upgradeAll() }
                                }
                            }
                            Rectangle { width: parent.width; height: 1; color: Theme.border }
                            RowLayout {
                                width: parent.width
                                Text { Layout.preferredWidth: 145; text: Ui.tr("Install by Package ID"); color: Theme.text; font.bold: true }
                                AppTextField { id: installBox; Layout.fillWidth: true; hint: "e.g. Microsoft.VisualStudioCode"
                                               onAccepted: page.wt.install(text) }
                                AppButton { kind: "success"; label: "Install"; enabled: !page.w.running; onClicked: page.wt.install(installBox.text) }
                            }
                        }
                        Card {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.leftMargin: 10
                            Layout.rightMargin: 10
                            Layout.bottomMargin: 10
                            padding: 10
                            RowLayout {
                                width: parent.width
                                Text { Layout.fillWidth: true; text: Ui.tr("Results"); color: Theme.text; font.bold: true }
                                AppButton { kind: "ghost"; implicitHeight: 28; label: "Clear"; onClicked: page.wt.clear() }
                            }
                            LogView {
                                width: parent.width
                                height: Math.max(120, parent.parent.height - 70)
                                model: page.wt.logModel
                                onClearRequested: page.wt.clear()
                            }
                        }
                    }

                    // --------------------------------------------- scripts
                    // Shown and copied only: the user runs them in PowerShell.
                    ColumnLayout {
                        spacing: 10
                        SectionHeading { Layout.fillWidth: true; Layout.margins: 10; Layout.bottomMargin: 0
                                         title: "Windows Scripts"; subtitle: "Copy a command and run it yourself in PowerShell." }
                        Repeater {
                            model: page.w.scripts || []
                            delegate: Card {
                                id: scriptCard
                                required property var modelData
                                property bool copied: false
                                Layout.fillWidth: true
                                Layout.leftMargin: 10
                                Layout.rightMargin: 10
                                RowLayout {
                                    width: parent.width
                                    spacing: 8
                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: 2
                                        Text { Layout.fillWidth: true; text: scriptCard.modelData.title + "  ·  " + scriptCard.modelData.author
                                               color: Theme.text; font.bold: true; font.pixelSize: Theme.boldSize; elide: Text.ElideRight }
                                        Text { Layout.fillWidth: true; text: scriptCard.modelData.description; color: Theme.muted
                                               font.pixelSize: Theme.smallSize; wrapMode: Text.WordWrap }
                                    }
                                    AppButton { kind: "neutral"; label: "Website"; onClicked: Backend.openUrl(scriptCard.modelData.website) }
                                    AppButton { label: scriptCard.copied ? "Copied" : "Copy"
                                                onClicked: { Backend.copyText(scriptCard.modelData.command); scriptCard.copied = true; copiedTimer.restart() } }
                                    Timer { id: copiedTimer; interval: 2000; onTriggered: scriptCard.copied = false }
                                }
                                Text { width: parent.width; text: scriptCard.modelData.command; color: Theme.text
                                       font.family: Theme.monoFamily; font.pixelSize: Theme.smallSize; wrapMode: Text.WrapAnywhere; textFormat: Text.PlainText }
                            }
                        }
                        Note { Layout.fillWidth: true; Layout.leftMargin: 14; Layout.rightMargin: 14
                               text: Ui.tr("Click Start, type PowerShell, right-click Windows PowerShell, choose Run as administrator, then paste the command and press Enter.") }
                        Note { Layout.fillWidth: true; Layout.leftMargin: 14; Layout.rightMargin: 14; style: "warning"
                               text: Ui.tr("These tools are made by other developers. The command downloads their newest script every time, Streamer Suite does not check it, and it can change Windows deeply. Create a restore point first.") }
                        Item { Layout.fillHeight: true }
                    }
                }
            }
        }
    }
}
