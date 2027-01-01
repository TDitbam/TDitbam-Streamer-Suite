import QtQuick
import QtQuick.Layouts
import StreamerSuite
import "../components"

Item {
    id: page
    readonly property var rem: Backend.reminders
    readonly property var s: rem.state
    onVisibleChanged: if (visible) rem.refresh()

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        PageHeader { Layout.fillWidth: true; title: "Reminders"; subtitle: "Streamer Suite says your reminders out loud at the time you choose." }
        AppTabBar {
            id: tabs
            pageName: "reminders"
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 2
            Layout.bottomMargin: 10
            tabs: ["Reminder times", "Voice"]
        }
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: tabs.currentIndex

            ScrollPage {
                Card {
                    width: parent.width
                    spacing: 12
                    RowLayout {
                        width: parent.width
                        SectionHeading { Layout.fillWidth: true; title: "Reminder times"; subtitle: "Up to 20 reminders: every day, on chosen days, or once on a date." }
                        AppButton { label: "+ Add reminder"; enabled: !!page.s.can_add && !page.s.editing; onClicked: page.rem.add() }
                    }
                    Note { font.pixelSize: Theme.bodySize; text: page.s.status || ""; style: page.s.status_style || "muted" }
                    Note { visible: !!page.s.ringing; style: "warning"; text: Ui.tr("Reminding now:") + " " + page.s.ringing }
                    Note { visible: text !== ""; text: page.s.message || ""; style: page.s.message_style || "muted" }
                }
                TimeList { controller: page.rem; withText: true; newTitle: "New reminder"; editTitle: "Edit reminder"; timeTitle: "Reminder time" }
                Note { text: Ui.tr("Reminders work while Streamer Suite is open, also in the tray. A Windows notification appears too, unless Windows Notifications is off in App Settings.") }
            }

            ScrollPage {
                Card {
                    width: parent.width
                    SectionHeading { title: "System TTS of the reminders"
                                     subtitle: "Separate from the System TTS button at the top of each page: that button and its shortcut never silence a reminder." }
                    AppSwitch { label: "Speak reminders"; checked: !!page.s.speak; onToggled: page.rem.setVoice("speak", checked) }
                    AppSwitch { label: "Send reminders into the microphone"; checked: !!page.s.to_mic; onToggled: page.rem.setVoice("to_mic", checked) }
                }
            }
        }
    }
}
