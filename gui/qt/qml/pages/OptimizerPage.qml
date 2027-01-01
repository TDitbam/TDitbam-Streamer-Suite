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
        spacing: 0
        PageHeader { Layout.fillWidth: true; title: "Optimizer"; subtitle: "Choose CPU behavior, manage programs optimized during streaming, and clean junk files." }

        Card {
            Layout.fillWidth: true
            Layout.leftMargin: Theme.pagePad
            Layout.rightMargin: Theme.pagePad
            padding: 12
            RowLayout {
                width: parent.width
                SectionHeading { Layout.fillWidth: true; title: "CPU Strategy"; subtitle: "Changes are applied immediately to the Optimizer core pool." }
                AppSwitch { label: "Exclude Core 0"; checked: !!page.s.exclude_core_0; onToggled: page.opt.setAndSave("exclude_core_0", checked) }
                AppSwitch { label: "Disable SMT"; checked: !!page.s.disable_smt; onToggled: page.opt.setAndSave("disable_smt", checked) }
                AppButton { kind: "danger"; label: "RESET CONFIG"; onClicked: page.opt.resetConfig() }
            }
            RowLayout {
                width: parent.width
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    Text { Layout.fillWidth: true; text: Ui.tr("High performance while a game runs"); color: Theme.text; font.pixelSize: Theme.bodySize; wrapMode: Text.WordWrap }
                    Text { Layout.fillWidth: true; text: Ui.tr("While the Optimizer runs, a game switches the Windows power plan to High performance. Closing the game or stopping the Optimizer switches to Balanced."); color: Theme.muted; font.pixelSize: Theme.smallSize; wrapMode: Text.WordWrap }
                }
                AppSwitch { objectName: "gamePowerSwitch"; checked: !!page.s.game_power_plan; onToggled: page.opt.setAndSave("game_power_plan", checked) }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.margins: Theme.pagePad
            Layout.topMargin: 8
            color: Theme.surface
            radius: Theme.radius
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 10
                AppTabBar { id: tabs; pageName: "optimizer"; Layout.alignment: Qt.AlignHCenter
                            tabs: ["Programs", "Supported Games", "Directories", "CPU Stability", "Cleanup"] }
                StackLayout {
                    id: tabStack
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: tabs.currentIndex

                    // ---------------------------------------------- programs
                    ColumnLayout {
                        spacing: 8
                        Rectangle {
                            Layout.fillWidth: true
                            color: Theme.surfaceAlt
                            radius: Theme.radiusSmall
                            implicitHeight: addColumn.implicitHeight + 20
                            ColumnLayout {
                                id: addColumn
                                anchors.fill: parent
                                anchors.margins: 10
                                AppTabBar { id: addModes; tabs: ["Quick Add", "Manual Entry"] }
                                StackLayout {
                                    Layout.fillWidth: true
                                    currentIndex: addModes.currentIndex
                                    implicitHeight: currentIndex === 0 ? quick.implicitHeight : manual.implicitHeight
                                    ColumnLayout {
                                        id: quick
                                        AppTextField { Layout.fillWidth: true; hint: "Search running processes..."
                                                       onTextEdited: page.opt.searchProcesses(text) }
                                        RowLayout {
                                            Layout.fillWidth: true
                                            // Keep the picked name: without a currentKey the combo
                                            // snaps back to the first entry after every click.
                                            AppComboBox { id: processPicker; Layout.fillWidth: true; items: page.s.process_choices || []
                                                          property string pickedName: ""
                                                          objectName: "processPicker"
                                                          currentKey: pickedName
                                                          onPicked: function(key) { pickedName = key } }
                                            AppComboBox { implicitWidth: 112; items: page.s.priorities || []; currentKey: page.s.priority
                                                          onPicked: function(key) { page.opt.setChoice("priority", key) } }
                                            AppButton { label: "Add Selected"; onClicked: page.opt.addSelectedProcess(processPicker.currentText) }
                                        }
                                    }
                                    RowLayout {
                                        id: manual
                                        AppTextField { id: manualEntry; Layout.fillWidth: true; hint: "game.exe"; translateHint: false
                                                       text: page.s.manual_entry || "" }
                                        AppComboBox { implicitWidth: 112; items: page.s.priorities || []; currentKey: page.s.priority
                                                      onPicked: function(key) { page.opt.setChoice("priority", key) } }
                                        AppButton { kind: "neutral"; label: "Browse .exe"; onClicked: page.opt.browseTarget() }
                                        AppButton { label: "Add"; onClicked: { page.opt.addTarget(manualEntry.text); manualEntry.clear() } }
                                    }
                                }
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: Ui.tr("Managed Programs"); color: Theme.text; font.bold: true; font.pixelSize: Theme.sectionSize }
                            Item { Layout.fillWidth: true }
                            Text { text: page.s.preset_summary || ""; color: Theme.muted; font.pixelSize: Theme.smallSize }
                        }
                        Rectangle {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            color: Theme.surfaceAlt
                            radius: Theme.radiusSmall
                            ListView {
                                id: targetList
                                anchors.fill: parent
                                anchors.margins: 6
                                clip: true
                                spacing: 6
                                model: page.opt.targetModel
                                ScrollBar.vertical: ScrollBar {}
                                delegate: Rectangle {
                                    required property string name
                                    required property string priority
                                    required property string affinity
                                    width: targetList.width - 10
                                    height: 46
                                    color: Theme.surface
                                    radius: 9
                                    border.color: Theme.border
                                    RowLayout {
                                        anchors.fill: parent
                                        anchors.leftMargin: 12
                                        anchors.rightMargin: 8
                                        Text { Layout.fillWidth: true; text: name; color: Theme.text; font.bold: true; font.pixelSize: Theme.boldSize; elide: Text.ElideRight }
                                        AppComboBox { implicitWidth: 210; items: page.s.affinity_choices || []; currentKey: affinity
                                                      onPicked: function(key) { page.opt.setGameAffinity(name, key) } }
                                        Text { text: priority; color: Theme.muted; font.pixelSize: Theme.smallSize }
                                        AppButton { kind: "ghost"; label: "Remove"; implicitHeight: 28
                                                    contentItem: Text { text: parent.text; color: "#FF8A8A"; font: parent.font
                                                                        horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                                    background: Rectangle { radius: 8; color: parent.hovered ? "#3B2328" : "transparent"; border.color: Theme.danger }
                                                    onClicked: page.opt.removeTarget(name) }
                                    }
                                }
                                Text { anchors.centerIn: parent; visible: targetList.count === 0; text: Ui.tr("No managed programs yet"); color: Theme.muted }
                            }
                        }
                    }

                    // --------------------------------------- supported games
                    ColumnLayout {
                        spacing: 8
                        Rectangle {
                            Layout.fillWidth: true
                            color: Theme.surfaceAlt
                            radius: Theme.radiusSmall
                            implicitHeight: gamesTools.implicitHeight + 20
                            ColumnLayout {
                                id: gamesTools
                                anchors.fill: parent
                                anchors.margins: 10
                                Note { Layout.fillWidth: true; text: Ui.tr("Games loaded from the active PopularGames config. The executable name is what Optimizer detects.") }
                                RowLayout {
                                    Layout.fillWidth: true
                                    AppTextField { Layout.fillWidth: true; hint: "Search supported games..."; onTextEdited: page.opt.searchGames(text) }
                                    Text { text: page.s.games_count || ""; color: Theme.muted; font.pixelSize: Theme.smallSize }
                                    AppButton { kind: "success"; enabled: !page.s.games_busy
                                                label: page.s.games_busy ? "UPDATING..." : "UPDATE GAME LIST"; onClicked: page.opt.updateGames() }
                                }
                                Note { Layout.fillWidth: true; text: page.s.games_status || "" }
                            }
                        }
                        Rectangle {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            color: Theme.surfaceAlt
                            radius: Theme.radiusSmall
                            border.color: Theme.border
                            ListView {
                                id: gameList
                                anchors.fill: parent
                                anchors.margins: 8
                                clip: true
                                model: page.opt.gameModel
                                reuseItems: true
                                ScrollBar.vertical: ScrollBar {}
                                delegate: RowLayout {
                                    required property int index
                                    required property string title
                                    required property string exe
                                    required property string policy
                                    required property string affinity
                                    width: gameList.width - 12
                                    height: 40
                                    spacing: 10
                                    Text { Layout.preferredWidth: 34; text: (index + 1) + "."; color: Theme.muted; font.family: Theme.monoFamily; horizontalAlignment: Text.AlignRight }
                                    Text { Layout.preferredWidth: 220; text: title; color: Theme.text; elide: Text.ElideRight; font.pixelSize: 13 }
                                    Text { Layout.fillWidth: true; text: exe; color: Theme.text; font.family: Theme.monoFamily; elide: Text.ElideRight }
                                    Text { Layout.preferredWidth: 120; text: policy; color: Theme.muted; elide: Text.ElideRight }
                                    AppComboBox { Layout.preferredWidth: 210; items: page.s.affinity_choices || []; currentKey: affinity
                                                  onPicked: function(key) { page.opt.setGameAffinity(exe, key) } }
                                }
                                Text { anchors.centerIn: parent; visible: gameList.count === 0; text: Ui.tr("No supported games found"); color: Theme.muted }
                            }
                        }
                    }

                    // ------------------------------------------ directories
                    ColumnLayout {
                        spacing: 8
                        Rectangle {
                            Layout.fillWidth: true
                            color: Theme.surfaceAlt
                            radius: Theme.radiusSmall
                            implicitHeight: dirRow.implicitHeight + 24
                            RowLayout {
                                id: dirRow
                                anchors.fill: parent
                                anchors.margins: 12
                                SectionHeading { Layout.fillWidth: true; title: "Managed Directories"; subtitle: "Apply a preferred core group to programs launched from a folder." }
                                AppComboBox { implicitWidth: 112; items: page.s.dir_priorities || []; currentKey: page.s.dir_priority
                                              onPicked: function(key) { page.opt.setChoice("dir_priority", key) } }
                                AppButton { label: "Add Managed Directory"; onClicked: page.opt.addPath() }
                            }
                        }
                        Rectangle {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            color: Theme.surfaceAlt
                            radius: Theme.radiusSmall
                            ListView {
                                id: pathList
                                anchors.fill: parent
                                anchors.margins: 6
                                clip: true
                                spacing: 6
                                model: page.opt.pathModel
                                ScrollBar.vertical: ScrollBar {}
                                delegate: Rectangle {
                                    required property string path
                                    required property string display
                                    required property string priority
                                    width: pathList.width - 10
                                    height: 44
                                    color: Theme.surface
                                    radius: 9
                                    border.color: Theme.border
                                    RowLayout {
                                        anchors.fill: parent
                                        anchors.leftMargin: 12
                                        anchors.rightMargin: 8
                                        Text { Layout.fillWidth: true; text: display; color: Theme.text; font.bold: true; elide: Text.ElideMiddle
                                               ToolTip.visible: hover.hovered; ToolTip.text: path
                                               HoverHandler { id: hover } }
                                        Text { text: priority; color: Theme.muted; font.pixelSize: Theme.smallSize }
                                        AppButton { kind: "ghost"; label: "Remove"; implicitHeight: 28; onClicked: page.opt.removePath(path) }
                                    }
                                }
                                Text { anchors.centerIn: parent; visible: pathList.count === 0; text: Ui.tr("No managed directories yet"); color: Theme.muted }
                            }
                        }
                    }

                    // ----------------------------------------- CPU Stability
                    Loader {
                        id: stabilityLoader
                        // Created on first open; it samples only while visible.
                        active: tabs.currentIndex === 3 || item !== null
                        asynchronous: true
                        source: "CpuStabilityTab.qml"
                        onLoaded: Backend.cpuStability.setTabVisible(tabs.currentIndex === 3 && page.visible)
                    }

                    // ----------------------------------------------- cleanup
                    CleanupTab {}
                }
            }
        }
    }
    Connections {
        target: tabs
        function onCurrentIndexChanged() { Backend.cpuStability.setTabVisible(tabs.currentIndex === 3 && page.visible) }
    }
    onVisibleChanged: Backend.cpuStability.setTabVisible(tabs.currentIndex === 3 && page.visible)
}
