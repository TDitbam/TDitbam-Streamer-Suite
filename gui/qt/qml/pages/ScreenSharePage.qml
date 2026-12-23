import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite
import "../components"

Item {
    id: page
    readonly property var ss: Backend.screenShare
    readonly property var s: ss.state

    component MenuRow: RowLayout {
        property string title
        property var items: []
        property var currentKey
        property string key
        width: parent ? parent.width : implicitWidth
        Text { Layout.preferredWidth: 130; text: Ui.tr(title); color: Theme.text; font.pixelSize: Theme.bodySize; elide: Text.ElideRight }
        AppComboBox { Layout.fillWidth: true; items: parent.items || []; currentKey: parent.currentKey
                      onPicked: function(k) { page.ss.set(parent.key, k) } }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        PageHeader { Layout.fillWidth: true; title: "Screen Share"
                     subtitle: "Show the phone screen on the PC and play the phone's sound on the PC. Separate from the Mobile Microphone." }
        ScrollPage {
            Layout.fillWidth: true
            Layout.fillHeight: true
            RowLayout {
                width: parent.width
                spacing: 10
                // ------------------------------------------------ left
                Card {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    Layout.alignment: Qt.AlignTop
                    SectionHeading { title: "Phone Screen"; subtitle: "Mirror the phone display into a window on the PC." }
                    InfoGrid { rows: [
                        { label: Ui.tr("Device"), value: (page.s.device || {}).text, style: (page.s.device || {}).style },
                        { label: Ui.tr("Screen Share Status"), value: (page.s.share_state || {}).text, style: (page.s.share_state || {}).style }
                    ] }
                    MenuRow { title: "Resolution"; key: "size"; items: page.s.sizes; currentKey: page.s.size }
                    MenuRow { title: "Frame Rate"; key: "fps"; items: page.s.fps_choices; currentKey: page.s.fps }
                    MenuRow { title: "Video Bit Rate"; key: "bitrate"; items: page.s.bitrates; currentKey: page.s.bitrate }
                    AppCheckBox { label: "Control the phone with mouse and keyboard"; checked: !!page.s.control
                                  onToggled: page.ss.set("control", checked) }
                    AppCheckBox { label: "Keep the phone awake (USB)"; checked: !!page.s.stay_awake
                                  onToggled: page.ss.set("stay_awake", checked) }
                    AppCheckBox { label: "Turn the phone screen off while sharing"; checked: !!page.s.screen_off
                                  onToggled: page.ss.set("screen_off", checked) }
                    GridLayout {
                        width: parent.width
                        columns: 2
                        AppButton { Layout.fillWidth: true; kind: "success"; label: "Start Screen Share"
                                    enabled: !page.s.active && !page.s.starting; onClicked: page.ss.start() }
                        AppButton { Layout.fillWidth: true; kind: "danger"; label: "Stop Screen Share"
                                    enabled: !!page.s.active; onClicked: page.ss.stop() }
                        AppButton { Layout.fillWidth: true; Layout.columnSpan: 2; kind: "neutral"
                                    label: "Connect Phone (Mobile Microphone page)"; onClicked: Backend.showPage("mobilemic") }
                    }
                    Note { text: Ui.tr("Connect the phone on the Mobile Microphone page first (USB or Wi-Fi). "
                                       + "Screen mirroring works on Android 5+; phone sound needs Android 11 or newer. "
                                       + "Keyboard shortcuts in the window: Alt+F full screen, Alt+H Home, Alt+B Back.") }
                }
                // ----------------------------------------------- right
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 1
                    Layout.alignment: Qt.AlignTop
                    spacing: 10
                    Card {
                        Layout.fillWidth: true
                        SectionHeading { title: "Phone Sound on PC"; subtitle: "Game, music and app sound from the phone plays on this PC." }
                        MenuRow { title: "Sound"; key: "audio"; items: page.s.audio_modes; currentKey: page.s.audio }
                        MenuRow { title: "Play On"; key: "output"; items: page.s.outputs; currentKey: page.s.output }
                        MenuRow { title: "USB Audio Buffer"; key: "usb_buffer"; items: page.s.usb_buffers; currentKey: page.s.usb_buffer }
                        Note { text: Ui.tr("The USB buffer is shared with the Mobile Microphone: a microphone running on USB restarts at once, "
                                           + "Screen Share uses it from the next start.") }
                        GridLayout {
                            width: parent.width
                            columns: 2
                            AppButton { Layout.fillWidth: true; label: "Apply Output Now"; onClicked: page.ss.applyOutput() }
                            AppButton { Layout.fillWidth: true; kind: "neutral"; label: "Refresh Audio Devices"; onClicked: page.ss.refreshOutputs() }
                        }
                        InfoGrid { rows: [ { label: Ui.tr("Sound Output"), value: page.s.sound_output } ] }
                        Note { text: Ui.tr("The Mobile Microphone keeps its own output (for example CABLE Input): Screen Share runs "
                                           + "its own copy of scrcpy so Windows keeps the two outputs apart. The default device of "
                                           + "Windows is never changed.") }
                    }
                    Card {
                        Layout.fillWidth: true
                        SectionHeading { title: "Use in OBS"; subtitle: "Stream or record the phone screen with its sound." }
                        AppButton { width: parent.width; label: "Open OBS"; onClicked: page.ss.openObs() }
                        Note { text: Ui.tr("1. Press Start Screen Share (a window titled \"TDitbam Phone Screen\" opens)\n"
                                           + "2. In OBS add Sources > Window Capture > [scrcpy.exe]: TDitbam Phone Screen\n"
                                           + "3. For the sound add Sources > Application Audio Capture > the same window, "
                                           + "or keep it on Desktop Audio\n"
                                           + "4. Keep the window open (it may be behind other windows, but not minimized)") }
                        Note { text: Ui.tr("OBS is optional: the window alone is enough to watch and control the phone.") }
                    }
                }
            }
        }
    }
}
