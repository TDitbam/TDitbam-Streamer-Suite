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
                     subtitle: "Show the phone screen on the PC, play the phone's sound on the PC, or both. Separate from the Mobile Microphone." }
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
                    MenuRow { title: "USB Picture Buffer"; key: "usb_video_buffer"; items: page.s.usb_video_buffers; currentKey: page.s.usb_video_buffer }
                    MenuRow { title: "Wi-Fi Picture Buffer"; key: "wifi_video_buffer"; items: page.s.wifi_video_buffers; currentKey: page.s.wifi_video_buffer }
                    Note { text: Ui.tr("The picture buffer makes a stuttering picture smoother, but the picture arrives later by the same amount. A running screen share reopens its window with a new value at once. To keep picture and sound together, choose about the same value as the phone sound buffer.") }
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
                        InfoGrid { rows: [
                            { label: Ui.tr("Phone Sound Status"), value: (page.s.sound_state || {}).text, style: (page.s.sound_state || {}).style },
                            { label: Ui.tr("Sound Output"), value: page.s.sound_output }
                        ] }
                        MenuRow { title: "Sound"; key: "audio"; items: page.s.audio_modes; currentKey: page.s.audio }
                        MenuRow { title: "Play On"; key: "output"; items: page.s.outputs; currentKey: page.s.output }
                        AppCheckBox { label: "Use the same buffers as the Mobile Microphone"; checked: !!page.s.same_buffer
                                      onToggled: page.ss.set("same_buffer", checked) }
                        MenuRow { title: "USB Audio Buffer"; key: "usb_buffer"; items: page.s.usb_buffers; currentKey: page.s.usb_buffer }
                        MenuRow { title: "Wi-Fi Audio Buffer"; key: "wifi_buffer"; items: page.s.wifi_buffers; currentKey: page.s.wifi_buffer }
                        Note { text: Ui.tr("The buffers are used by the phone sound only, unless they are linked: then they are the same values as on the Mobile Microphone page. A running phone sound restarts with a new value at once. Sound breaks up: choose a larger one. Sound lags behind the picture: choose a smaller one.") }
                        GridLayout {
                            width: parent.width
                            columns: 2
                            AppButton { Layout.fillWidth: true; kind: "success"; label: "Start Phone Sound"
                                        enabled: !page.s.sound_active && !page.s.sound_starting; onClicked: page.ss.startSound() }
                            AppButton { Layout.fillWidth: true; kind: "danger"; label: "Stop Phone Sound"
                                        enabled: !!page.s.sound_active; onClicked: page.ss.stopSound() }
                            AppButton { Layout.fillWidth: true; label: "Apply Output Now"; onClicked: page.ss.applyOutput() }
                            AppButton { Layout.fillWidth: true; kind: "neutral"; label: "Refresh Audio Devices"; onClicked: page.ss.refreshOutputs() }
                        }
                        Note { text: Ui.tr("The screen and the sound run separately: start only the one you need, or both. The Mobile Microphone keeps its own output (for example CABLE Input). The default device of Windows is never changed.") }
                    }
                    Card {
                        Layout.fillWidth: true
                        SectionHeading { title: "Use in OBS"; subtitle: "Stream or record the phone screen with its sound." }
                        AppButton { width: parent.width; label: "Open OBS"; onClicked: page.ss.openObs() }
                        Note { text: Ui.tr("1. Press Start Screen Share (a window titled \"TDitbam Phone Screen\" opens)\n2. In OBS add Sources > Window Capture > [scrcpy.exe]: TDitbam Phone Screen\n3. For the sound press Start Phone Sound, then add Sources > Application Audio Capture > TDitbam Phone Sound, or keep it on Desktop Audio\n4. Keep the windows open (they may be behind other windows, but not minimized)") }
                        Note { text: Ui.tr("OBS is optional: the window alone is enough to watch and control the phone.") }
                    }
                }
            }
        }
    }
}
