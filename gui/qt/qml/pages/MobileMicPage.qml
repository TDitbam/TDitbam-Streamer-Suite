import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite
import "../components"

Item {
    id: page
    readonly property var mm: Backend.mobileMic
    readonly property var s: mm.state
    readonly property var f: s.fields || ({})
    readonly property bool busy: !!s.busy
    readonly property var ss: Backend.screenShare
    readonly property var sh: ss.state

    // ---------------------------------------------------- local helpers
    component Bold: Text {
        property string label
        text: Ui.tr(label)
        color: Theme.text
        font.family: Theme.fontFamily
        font.pixelSize: Theme.boldSize
        font.bold: true
        topPadding: 6
    }
    component Buttons: GridLayout {
        width: parent ? parent.width : implicitWidth
        columns: 2
        columnSpacing: 6
        rowSpacing: 6
    }
    component Btn: AppButton {
        Layout.fillWidth: true
        implicitWidth: 60
    }
    // Text field bound to a controller field; ``commit`` runs on Enter / focus loss.
    component FieldRow: RowLayout {
        id: row
        property string title
        property string key
        property string hint: ""
        property bool narrow: false
        property var commit: null
        width: parent ? parent.width : implicitWidth
        Text { Layout.fillWidth: row.narrow; Layout.preferredWidth: row.narrow ? -1 : 170; text: Ui.tr(row.title)
               color: Theme.text; font.pixelSize: Theme.bodySize; wrapMode: Text.WordWrap }
        AppTextField {
            Layout.fillWidth: !row.narrow
            Layout.preferredWidth: row.narrow ? 80 : -1
            horizontalAlignment: row.narrow ? TextInput.AlignHCenter : TextInput.AlignLeft
            hint: row.hint
            text: page.f[row.key] === undefined ? "" : page.f[row.key]
            onTextEdited: page.mm.setField(row.key, text)
            onCommitted: if (row.commit) row.commit()
        }
    }
    component Toggle: AppCheckBox {
        property string key
        checked: !!page.s[key]
        onToggled: page.mm.setToggle(key, checked)
    }
    component Menu2: RowLayout {
        property string title
        property var items: []
        property var currentKey
        signal chosen(var key)
        width: parent ? parent.width : implicitWidth
        Text { Layout.preferredWidth: 130; text: Ui.tr(parent.title); color: Theme.text; font.pixelSize: Theme.bodySize; elide: Text.ElideRight }
        AppComboBox { Layout.fillWidth: true; items: parent.items || []; currentKey: parent.currentKey
                      onPicked: function(k) { parent.chosen(k) } }
    }

    // Menu of Phone Screen / Phone Sound: saved by the Screen Share controller.
    component ShareMenu: RowLayout {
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
        PageHeader {
            Layout.fillWidth: true
            title: "Phone"
            subtitle: "Everything for the Android phone over USB or Wi-Fi: microphone, screen, sound and webcam."
            Badge { text: page.s.badge || Ui.tr("Disconnected"); style: page.s.badge_style || "muted" }
        }
        AppTabBar {
            id: tabs
            pageName: "mobilemic"
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 2
            Layout.bottomMargin: 10
            tabs: ["Microphone", "Connection", "Audio", "Phone Screen", "Phone Sound", "Phone Webcam", "Tools & Log"]
        }
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: tabs.currentIndex

            ScrollPage {
                RowLayout {
                    width: parent.width
                    spacing: 10
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.alignment: Qt.AlignTop
                        spacing: 10
                        Card {
                            Layout.fillWidth: true
                            SectionHeading { title: "Microphone Control Panel"; subtitle: "Start the microphone without typing any command." }
                            Buttons {
                                Btn { kind: "success"; label: "Start Microphone"; enabled: !!page.s.can_start; onClicked: page.mm.command("start_mic") }
                                Btn { kind: "danger"; label: "Stop Microphone"; enabled: !!page.s.can_stop; onClicked: page.mm.command("stop_mic") }
                                Btn { label: "Restart Microphone"; enabled: !!page.s.can_restart; onClicked: page.mm.command("restart_mic") }
                                Btn { kind: "neutral"; label: "Copy Generated Command"; onClicked: page.mm.copyCommand() }
                                Btn { kind: "neutral"; label: "Reset Settings"; onClicked: page.mm.resetSettings() }
                            }
                            RowLayout {
                                width: parent.width
                                Text { Layout.fillWidth: true; text: Ui.tr("Audio Level (CABLE Input)"); color: Theme.muted; font.pixelSize: Theme.smallSize }
                                Text { text: page.s.level_text || "—"; color: Theme.muted; font.pixelSize: Theme.smallSize }
                            }
                            Rectangle {
                                width: parent.width; height: 12; radius: 6; color: Theme.surfaceHover
                                Rectangle { width: parent.width * Math.max(0, Math.min(1, page.s.level || 0)); height: parent.height
                                            radius: 6; color: Theme.success }
                            }
                            AppButton { width: parent.width; label: page.s.testing ? "Speak into the phone… (5 s)" : "Test Microphone"
                                        enabled: !page.s.testing; onClicked: page.mm.testMicrophone() }
                            Text { width: parent.width; visible: text.length > 0; text: page.s.command_text || ""; color: Theme.muted
                                   font.family: Theme.monoFamily; font.pixelSize: 11; wrapMode: Text.WrapAnywhere; textFormat: Text.PlainText }
                            GridLayout {
                                width: parent.width
                                columns: 2
                                Toggle { Layout.fillWidth: true; key: "auto_detect"; label: "Auto Detect Device" }
                                Toggle { Layout.fillWidth: true; key: "auto_connect"; label: "Auto Connect" }
                                Toggle { Layout.fillWidth: true; key: "auto_reconnect"; label: "Auto Reconnect" }
                                Toggle { Layout.fillWidth: true; key: "auto_start"; label: "Auto Start Microphone" }
                                Toggle { Layout.fillWidth: true; key: "auto_connect_after_tcpip"; label: "Auto Connect After Enable TCP/IP" }
                                Toggle { Layout.fillWidth: true; key: "remember_device"; label: "Remember Last Device" }
                                Toggle { Layout.fillWidth: true; key: "remember_ip"; label: "Remember Last IP Address" }
                                AppCheckBox { Layout.fillWidth: true; label: "Start Minimized"; checked: !!Backend.settings.state.start_minimized
                                              onToggled: Backend.settings.setAndSave("start_minimized", checked) }
                                AppCheckBox { Layout.fillWidth: true; label: "Minimize to System Tray"; checked: !!Backend.settings.state.minimize_to_tray
                                              onToggled: Backend.settings.setAndSave("minimize_to_tray", checked) }
                                AppCheckBox { Layout.fillWidth: true; label: "Launch with Windows"; checked: !!Backend.settings.state.run_on_startup
                                              onToggled: Backend.settings.setAndSave("run_on_startup", checked) }
                            }
                            Bold { label: "USB first, Wi-Fi backup" }
                            AppCheckBox { label: "Wi-Fi backup when USB is unplugged"; checked: !!page.s.wifi_failover
                                          onToggled: page.mm.setFailover(checked) }
                            Note { text: Ui.tr("USB is always used first. With Wi-Fi backup on, the phone stays reachable over Wi-Fi "
                                               + "(ADB TCP/IP is turned on over USB before the microphone or Screen Share starts): when the cable is pulled the "
                                               + "microphone, Screen Share and Phone Webcam move to Wi-Fi at once, and back to USB when it "
                                               + "returns. After a phone restart the first start takes a few seconds longer while the backup is prepared.") }
                            FieldRow { title: "Max Reconnect Attempts (0 = no limit)"; key: "reconnect_limit"; narrow: true
                                       commit: page.mm.commitReconnectLimit }
                            Note { text: Ui.tr("Start Minimized, Minimize to System Tray and Launch with Windows are shared with App Settings.") }
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.alignment: Qt.AlignTop
                        spacing: 10
                        Card {
                            Layout.fillWidth: true
                            SectionHeading { title: "Device Information"; subtitle: "Values are read from the phone over ADB." }
                            RowLayout {
                                width: parent.width
                                Text { text: Ui.tr("Device"); color: Theme.muted; font.pixelSize: Theme.smallSize }
                                AppComboBox {
                                    Layout.fillWidth: true
                                    items: (page.s.devices && page.s.devices.length) ? page.s.devices : [{ key: "", label: Ui.tr("No devices") }]
                                    currentKey: page.s.selected_device || ""
                                    onPicked: function(k) { if (k) page.mm.selectDevice(k) }
                                }
                            }
                            InfoGrid {
                                readonly property var i: page.s.info || ({})
                                rows: [
                                    { label: Ui.tr("Device Name"), value: i.name }, { label: Ui.tr("Device Manufacturer"), value: i.manufacturer },
                                    { label: Ui.tr("Device Model"), value: i.model }, { label: Ui.tr("Android Version"), value: i.android },
                                    { label: Ui.tr("Device Serial"), value: i.serial }, { label: Ui.tr("IP Address"), value: i.ip },
                                    { label: Ui.tr("ADB Port"), value: i.port }, { label: Ui.tr("Connection Type"), value: i.connection },
                                    { label: Ui.tr("Connection Status"), value: i.status }, { label: Ui.tr("Authorization Status"), value: i.authorization },
                                    { label: Ui.tr("ADB Version"), value: i.adb_version }, { label: Ui.tr("scrcpy Version"), value: i.scrcpy_version }
                                ]
                            }
                        }
                        Card {
                            Layout.fillWidth: true
                            SectionHeading { title: "Status Monitoring"; subtitle: "Only values that are actually measured are shown." }
                            InfoGrid { rows: (page.s.status || []).concat([
                                { label: Ui.tr("Last Error"), value: page.s.last_error || "—", style: page.s.last_error ? "danger" : "" }]) }
                        }
                    }
                }
            }

            ScrollPage {
                RowLayout {
                    width: parent.width
                    spacing: 10
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.alignment: Qt.AlignTop
                        spacing: 10
                        Card {
                            Layout.fillWidth: true
                            SectionHeading { title: "Connection Mode"
                                             subtitle: "Legacy ADB TCP/IP and Wireless debugging are separate: they use different ports and steps." }
                            AppComboBox { width: parent.width; items: page.s.modes || []; currentKey: page.s.mode
                                          onPicked: function(k) { page.mm.setMode(k) } }
                            Note { text: page.s.mode_hint || "" }
                            AppButton { width: parent.width; implicitHeight: 42; kind: "success"; label: "USB to Wi-Fi (Automatic)"
                                        enabled: !page.busy; onClicked: page.mm.usbToWifi() }
                            RowLayout {
                                width: parent.width
                                ProgressBar {
                                    id: bar
                                    Layout.fillWidth: true
                                    from: 0; to: 1
                                    value: page.s.progress || 0
                                    background: Rectangle { implicitHeight: 10; radius: 5; color: Theme.surfaceHover }
                                    contentItem: Item {
                                        implicitHeight: 10
                                        Rectangle { width: bar.visualPosition * parent.width; height: parent.height; radius: 5; color: Theme.accent }
                                    }
                                }
                                AppButton { implicitHeight: 28; implicitWidth: 90; kind: "danger"; label: "Cancel"
                                            enabled: !!page.s.can_cancel; onClicked: page.mm.command("cancel") }
                            }
                            Note { visible: text.length > 0; text: (page.s.progress_text || {}).text || ""; style: (page.s.progress_text || {}).style || "muted" }
                            Bold { label: "ADB" }
                            Buttons {
                                Btn { kind: "neutral"; label: "Refresh Devices"; onClicked: page.mm.command("refresh_devices") }
                                Btn { kind: "neutral"; label: "Start ADB Server"; onClicked: page.mm.command("start_adb_server") }
                                Btn { label: "Connect USB"; enabled: !page.busy; onClicked: page.mm.command("connect_usb") }
                                Btn { kind: "danger"; label: "Disconnect"; onClicked: page.mm.command("disconnect") }
                                Btn { kind: "neutral"; label: "Reconnect"; enabled: !page.busy; onClicked: page.mm.command("reconnect") }
                                Btn { kind: "neutral"; label: "Detect Device IP"; onClicked: page.mm.command("detect_ip") }
                            }
                            Bold { label: "Legacy ADB TCP/IP" }
                            Buttons {
                                Btn { label: "Enable ADB TCP/IP"; enabled: !page.busy; onClicked: page.mm.enableTcpip() }
                                Btn { kind: "neutral"; label: "Disable ADB TCP/IP"; enabled: !page.busy; onClicked: page.mm.command("disable_tcpip") }
                            }
                            Bold { label: "On the phone" }
                            Buttons {
                                columns: 1
                                Btn { kind: "neutral"; label: "Open Android Developer Options"; onClicked: page.mm.command("developer_options") }
                                Btn { kind: "neutral"; label: "Open Android Wireless Debugging Settings"; onClicked: page.mm.command("wireless_debugging") }
                            }
                            Note { text: Ui.tr("Disconnect only drops this PC's link. The phone keeps listening on its TCP/IP port "
                                               + "until you press Disable ADB TCP/IP or restart the phone.") }
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.alignment: Qt.AlignTop
                        spacing: 10
                        Card {
                            Layout.fillWidth: true
                            SectionHeading { title: "TCP/IP Configuration"; subtitle: "Used by USB to Wi-Fi and Enable ADB TCP/IP." }
                            FieldRow { title: "Device IP Address"; key: "ip"; hint: "detected automatically"; commit: page.mm.commitTcpipFields }
                            FieldRow { title: "TCP/IP Port"; key: "tcpip_port"; hint: "5555"; commit: page.mm.commitTcpipFields }
                            FieldRow { title: "Connection Timeout (s)"; key: "timeout"; hint: "10"; commit: page.mm.commitTcpipFields }
                            Toggle { key: "auto_detect_ip"; label: "Auto Detect IP Address" }
                            Toggle { key: "remember_ip"; label: "Remember Last IP Address" }
                            Toggle { key: "auto_connect_after_tcpip"; label: "Auto Connect After Enable TCP/IP" }
                            Toggle { key: "auto_start"; label: "Auto Start Microphone After Connect" }
                            Note { text: Ui.tr("Security: legacy ADB TCP/IP accepts connections from your local network without pairing. "
                                               + "Use it only on a private, trusted Wi-Fi. Streamer Suite never opens router ports.") }
                        }
                        Card {
                            Layout.fillWidth: true
                            SectionHeading { title: "Wireless Debugging (Pairing)"
                                             subtitle: "Android 11+: Settings > Developer options > Wireless debugging > Pair device with pairing code." }
                            FieldRow { title: "Device IP Address"; key: "pair_ip"; hint: "192.168.1.20" }
                            FieldRow { title: "Connection Port"; key: "pair_conn_port"; hint: "from Wireless debugging" }
                            FieldRow { title: "Pairing Port"; key: "pair_port"; hint: "from the pairing dialog" }
                            FieldRow { title: "Pairing Code"; key: "pair_code"; hint: "6 digits (not saved)" }
                            Buttons {
                                Btn { label: "Pair Wireless Device"; enabled: !page.busy; onClicked: page.mm.pair() }
                                Btn { label: "Connect Wireless"; enabled: !page.busy; onClicked: page.mm.connectWireless() }
                            }
                            Note { text: Ui.tr("The pairing port and the connection port are different numbers and both change; "
                                               + "5555 is not used here. After a phone restart the new port is found with mDNS.") }
                        }
                    }
                }
            }

            ScrollPage {
                RowLayout {
                    width: parent.width
                    spacing: 10
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.alignment: Qt.AlignTop
                        spacing: 10
                        Card {
                            Layout.fillWidth: true
                            SectionHeading { title: "Clean phone microphone"; subtitle: "Removes fans, keyboards, music and other people's voices from the phone microphone. The clean voice goes into CABLE Input." }
                            RowLayout {
                                width: parent.width
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 1
                                    Text { Layout.fillWidth: true; text: Ui.tr("Clean the phone microphone"); color: Theme.text; font.pixelSize: Theme.bodySize; wrapMode: Text.WordWrap }
                                    Text { Layout.fillWidth: true; text: Ui.tr("A running microphone restarts at once: the sound stops for about 2 seconds."); color: Theme.muted; font.pixelSize: Theme.smallSize; wrapMode: Text.WordWrap }
                                }
                                AppSwitch { objectName: "phoneFilterSwitch"; checked: !!page.s.noise_filter; onToggled: page.mm.setNoiseFilter(checked) }
                            }
                            FilterOptions {
                                engine: page.s.noise_engine || "hush"; strength: page.s.noise_strength || "full"; boost: page.s.mic_boost || 100
                                onEnginePicked: function(key) { page.mm.setNoiseEngine(key) }
                                onStrengthPicked: function(key) { page.mm.setNoiseStrength(key) }
                                onBoostPicked: function(percent) { page.mm.setMicBoost(percent) }
                            }
                            Note { visible: page.s.filter_running === "on"; style: "success"; text: Ui.tr("The noise filter is working on the phone microphone.") }
                            Note { visible: page.s.filter_running === "missing"; style: "warning"; text: Ui.tr("The noise filter is not installed. Install Streamer Suite again.") }
                            Note { text: Ui.tr("While it is on, the codec, bitrate and output buffer are not used, and the buffer is at least 30 ms. Turn off the noise removal in Discord or OBS.") }
                        }
                        Card {
                            Layout.fillWidth: true
                            SectionHeading { title: "Audio Settings"; subtitle: "Options are checked against the installed scrcpy." }
                            Menu2 { title: "Audio Source"; items: page.s.sources; currentKey: page.s.source
                                    onChosen: function(k) { page.mm.setSource(k) } }
                            Menu2 { title: "Audio Codec"; items: page.s.codecs; currentKey: page.s.codec
                                    onChosen: function(k) { page.mm.setCodec(k) } }
                            RowLayout {
                                width: parent.width
                                Text { Layout.fillWidth: true; text: Ui.tr("Wi-Fi Audio Buffer (ms)"); color: Theme.text; font.pixelSize: Theme.bodySize }
                                AppTextField {
                                    implicitWidth: 80
                                    horizontalAlignment: TextInput.AlignHCenter
                                    text: String(page.s.buffer === undefined ? "" : page.s.buffer)
                                    onTextEdited: page.mm.setField("buffer", text)
                                    onCommitted: page.mm.commitBufferEntry()
                                }
                            }
                            AppSlider {
                                width: parent.width
                                from: page.s.buffer_min || 0; to: page.s.buffer_max || 1000; stepSize: page.s.buffer_step || 10
                                value: page.s.buffer || 0
                                onMoved: page.mm.setBufferPreview(value)
                                onPressedChanged: if (!pressed) page.mm.commitAudio()
                            }
                            GridLayout {
                                width: parent.width
                                columns: 3
                                columnSpacing: 4
                                rowSpacing: 4
                                Repeater {
                                    model: (page.s.presets || []).length
                                    delegate: AppButton {
                                        required property int index
                                        readonly property var preset: page.s.presets[index]
                                        Layout.fillWidth: true
                                        implicitHeight: 42
                                        implicitWidth: 60
                                        kind: "neutral"
                                        translate: false
                                        label: preset ? Ui.tr(preset.label) + "\n" + preset.value + " ms" : ""
                                        font.pixelSize: Theme.smallSize
                                        font.bold: false
                                        onClicked: page.mm.applyPreset(preset.value)
                                    }
                                }
                            }
                            Menu2 { title: "USB Audio Buffer"; items: page.s.usb_buffers; currentKey: page.s.usb_buffer
                                    onChosen: function(k) { page.mm.setUsbBuffer(k) } }
                            Note { text: Ui.tr("The Wi-Fi buffer is used while the phone is on Wi-Fi, the USB buffer while it is on the cable. A running microphone restarts with the new value at once. Sound breaks up: choose a larger one.") }
                            Note { text: Ui.tr("Presets are starting points to experiment with, not a stability guarantee. The buffer is a "
                                               + "setting, not a measured delay. A larger buffer keeps audio continuous on busy Wi-Fi.") }
                            Bold { label: "Advanced Audio Settings" }
                            FieldRow { title: "Audio Output Buffer (ms)"; key: "output_buffer"; narrow: true; commit: page.mm.commitAudio }
                            RowLayout {
                                width: parent.width
                                visible: !!page.s.show_bitrate
                                Text { Layout.fillWidth: true; text: Ui.tr("Audio Bitrate"); color: Theme.text; font.pixelSize: Theme.bodySize }
                                Text { text: (page.s.bitrate || 0) + " kbps"; color: Theme.text; font.bold: true }
                            }
                            AppSlider {
                                width: parent.width
                                visible: !!page.s.show_bitrate
                                from: page.s.bitrate_min || 0; to: page.s.bitrate_max || 512; stepSize: 16
                                value: page.s.bitrate || 0
                                onMoved: page.mm.setBitrate(value)
                                onPressedChanged: if (!pressed) page.mm.commitAudio()
                            }
                            RowLayout {
                                width: parent.width
                                AppCheckBox { Layout.fillWidth: true; label: "Require Audio"; checked: !!page.s.require_audio
                                              onToggled: page.mm.setRequireAudio(checked) }
                                AppButton { label: "Reset Audio Settings"; onClicked: page.mm.resetAudio() }
                            }
                            Note { text: Ui.tr("Require Audio makes scrcpy stop with an error when audio cannot start, so failures are "
                                               + "visible. Bitrate applies to Opus and AAC only.") }
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.alignment: Qt.AlignTop
                        spacing: 10
                        Card {
                            Layout.fillWidth: true
                            readonly property var vb: page.s.vb || ({})
                            SectionHeading { title: "VB-CABLE Virtual Audio Driver"
                                             subtitle: "Turns scrcpy's playback into a microphone that OBS and Discord can select." }
                            InfoGrid { rows: [
                                { label: Ui.tr("VB-CABLE Status"), value: (page.s.vb || {}).state, style: (page.s.vb || {}).style },
                                { label: Ui.tr("CABLE Input (Playback)"), value: (page.s.vb || {}).playback },
                                { label: Ui.tr("CABLE Output (Recording)"), value: (page.s.vb || {}).recording },
                                { label: Ui.tr("Driver"), value: (page.s.vb || {}).driver }
                            ] }
                            Buttons {
                                Btn { kind: "success"; label: "Install VB-CABLE"; enabled: !!(page.s.vb || {}).can_install; onClicked: page.mm.installVbcable() }
                                Btn { kind: "neutral"; label: "Refresh"; onClicked: page.mm.command("refresh_audio") }
                            }
                            Note { visible: text.length > 0; text: (page.s.vb || {}).progress || "" }
                            Buttons {
                                Btn { kind: "neutral"; label: "VB-CABLE Website"; onClicked: page.mm.command("vbcable_site") }
                                Btn { kind: "neutral"; label: "Support VB-Audio"; onClicked: page.mm.command("vbcable_donate") }
                            }
                            Note { text: Ui.tr("VB-CABLE Virtual Audio Driver — developed by VB-Audio Software (www.vb-cable.com). "
                                               + "License: Donationware. VB-CABLE is a donationware, all participations are welcome. "
                                               + "It is not part of TDitbam Streamer Suite and is not removed when Streamer Suite is "
                                               + "uninstalled. Installing it needs administrator permission and Windows asks you to "
                                               + "trust the VB-Audio driver; Windows may need a restart afterwards.") }
                        }
                        Card {
                            Layout.fillWidth: true
                            SectionHeading { title: "Windows Audio Output"; subtitle: "scrcpy plays the phone's microphone on a Windows output device." }
                            AppButton { width: parent.width; implicitHeight: 42; kind: "success"; label: "Send scrcpy Audio to CABLE Input"
                                        onClicked: page.mm.routeToCable() }
                            Note { text: Ui.tr("Sets scrcpy's own output device the same way the Windows Volume Mixer does. The default "
                                               + "device and other apps are not changed. The microphone must be running. If no virtual "
                                               + "cable is installed, the VB-CABLE download page opens.") }
                            Buttons {
                                Btn { label: "Open Windows Volume Mixer"; onClicked: page.mm.command("volume_mixer") }
                                Btn { kind: "neutral"; label: "Open Sound Settings"; onClicked: page.mm.command("sound_settings") }
                                Btn { kind: "neutral"; label: "Open Recording Devices"; onClicked: page.mm.command("recording_devices") }
                                Btn { kind: "neutral"; label: "Refresh Audio Devices"; onClicked: page.mm.command("refresh_audio") }
                            }
                            Note { text: (page.s.cable_hint || {}).text || ""; style: (page.s.cable_hint || {}).style || "muted" }
                            Rectangle {
                                width: parent.width
                                implicitHeight: Math.max(110, devicesText.implicitHeight + 16)
                                radius: 10; color: Theme.input; border.color: Theme.border
                                TextEdit {
                                    id: devicesText
                                    x: 8; y: 8; width: parent.width - 16
                                    readOnly: true; selectByMouse: true
                                    text: page.s.audio_devices || ""
                                    color: Theme.text; font.family: Theme.monoFamily; font.pixelSize: 12
                                    wrapMode: TextEdit.Wrap
                                    textFormat: TextEdit.PlainText
                                }
                            }
                            Note { text: Ui.tr("1. Start Mobile Microphone\n2. Press Send scrcpy Audio to CABLE Input\n"
                                               + "   (or set scrcpy's Output device to CABLE Input in the Volume Mixer)\n"
                                               + "3. Choose CABLE Output as the microphone in OBS or Discord") }
                            Note { text: Ui.tr("Pipeline: Android mic → USB / Wi-Fi ADB → scrcpy → Windows audio routing → "
                                               + "CABLE Input → CABLE Output → OBS / Discord. Streamer Suite does not change your default "
                                               + "device or install drivers.") }
                        }
                    }
                }
            }

            ScrollPage {
                RowLayout {
                    width: parent.width
                    spacing: 10
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.alignment: Qt.AlignTop
                        spacing: 10
                        Card {
                            Layout.fillWidth: true
                            SectionHeading { title: "Phone Screen"; subtitle: "Mirror the phone display into a window on the PC." }
                            InfoGrid { rows: [
                                { label: Ui.tr("Device"), value: (page.sh.device || {}).text, style: (page.sh.device || {}).style },
                                { label: Ui.tr("Screen Share Status"), value: (page.sh.share_state || {}).text, style: (page.sh.share_state || {}).style }
                            ] }
                            ShareMenu { title: "Resolution"; key: "size"; items: page.sh.sizes; currentKey: page.sh.size }
                            ShareMenu { title: "Frame Rate"; key: "fps"; items: page.sh.fps_choices; currentKey: page.sh.fps }
                            ShareMenu { title: "Video Bit Rate"; key: "bitrate"; items: page.sh.bitrates; currentKey: page.sh.bitrate }
                            ShareMenu { title: "USB Picture Buffer"; key: "usb_video_buffer"; items: page.sh.usb_video_buffers; currentKey: page.sh.usb_video_buffer }
                            ShareMenu { title: "Wi-Fi Picture Buffer"; key: "wifi_video_buffer"; items: page.sh.wifi_video_buffers; currentKey: page.sh.wifi_video_buffer }
                            Note { text: Ui.tr("The picture buffer makes a stuttering picture smoother, but the picture arrives later by the same amount. A running screen share reopens its window with a new value at once. To keep picture and sound together, choose about the same value as the phone sound buffer.") }
                            AppCheckBox { label: "Control the phone with mouse and keyboard"; checked: !!page.sh.control
                                          onToggled: page.ss.set("control", checked) }
                            AppCheckBox { label: "Keep the phone awake (USB)"; checked: !!page.sh.stay_awake
                                          onToggled: page.ss.set("stay_awake", checked) }
                            AppCheckBox { label: "Turn the phone screen off while sharing"; checked: !!page.sh.screen_off
                                          onToggled: page.ss.set("screen_off", checked) }
                            GridLayout {
                                width: parent.width
                                columns: 2
                                AppButton { Layout.fillWidth: true; kind: "success"; label: "Start Screen Share"
                                            enabled: !page.sh.active && !page.sh.starting; onClicked: page.ss.start() }
                                AppButton { Layout.fillWidth: true; kind: "danger"; label: "Stop Screen Share"
                                            enabled: !!page.sh.active; onClicked: page.ss.stop() }
                                AppButton { Layout.fillWidth: true; Layout.columnSpan: 2; kind: "neutral"
                                            label: "Connect Phone"; onClicked: tabs.currentIndex = 1 }
                            }
                            Note { text: Ui.tr("Connect the phone on the Phone page first (USB or Wi-Fi). "
                                               + "Screen mirroring works on Android 5+; phone sound needs Android 11 or newer. "
                                               + "Keyboard shortcuts in the window: Alt+F full screen, Alt+H Home, Alt+B Back.") }
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.alignment: Qt.AlignTop
                        spacing: 10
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

            ScrollPage {
                Card {
                    width: parent.width
                    SectionHeading { title: "Phone Sound on PC"; subtitle: "Game, music and app sound from the phone plays on this PC." }
                    InfoGrid { rows: [
                        { label: Ui.tr("Phone Sound Status"), value: (page.sh.sound_state || {}).text, style: (page.sh.sound_state || {}).style },
                        { label: Ui.tr("Sound Output"), value: page.sh.sound_output }
                    ] }
                    ShareMenu { title: "Sound"; key: "audio"; items: page.sh.audio_modes; currentKey: page.sh.audio }
                    ShareMenu { title: "Play On"; key: "output"; items: page.sh.outputs; currentKey: page.sh.output }
                    AppCheckBox { label: "Use the same buffers as the Mobile Microphone"; checked: !!page.sh.same_buffer
                                  onToggled: page.ss.set("same_buffer", checked) }
                    ShareMenu { title: "USB Audio Buffer"; key: "usb_buffer"; items: page.sh.usb_buffers; currentKey: page.sh.usb_buffer }
                    ShareMenu { title: "Wi-Fi Audio Buffer"; key: "wifi_buffer"; items: page.sh.wifi_buffers; currentKey: page.sh.wifi_buffer }
                    Note { text: Ui.tr("The buffers are used by the phone sound only, unless they are linked: then they are the same values as on the Phone page. A running phone sound restarts with a new value at once. Sound breaks up: choose a larger one. Sound lags behind the picture: choose a smaller one.") }
                    GridLayout {
                        width: parent.width
                        columns: 2
                        AppButton { Layout.fillWidth: true; kind: "success"; label: "Start Phone Sound"
                                    enabled: !page.sh.sound_active && !page.sh.sound_starting; onClicked: page.ss.startSound() }
                        AppButton { Layout.fillWidth: true; kind: "danger"; label: "Stop Phone Sound"
                                    enabled: !!page.sh.sound_active; onClicked: page.ss.stopSound() }
                        AppButton { Layout.fillWidth: true; label: "Apply Output Now"; onClicked: page.ss.applyOutput() }
                        AppButton { Layout.fillWidth: true; kind: "neutral"; label: "Refresh Audio Devices"; onClicked: page.ss.refreshOutputs() }
                    }
                    Note { text: Ui.tr("The screen and the sound run separately: start only the one you need, or both. The Mobile Microphone keeps its own output (for example CABLE Input). The default device of Windows is never changed.") }
                }
            }

            ScrollPage {
                Card {
                    width: parent.width
                    id: camCard
                    readonly property var cam: page.s.camera || ({})
                    readonly property var camState: page.s.camera_state || ({})
                    SectionHeading { title: "Phone Webcam"; subtitle: "Use the phone camera as a webcam through scrcpy and OBS Virtual Camera." }
                    Menu2 { title: "Camera"; items: camCard.cam.cameras; currentKey: camCard.cam.camera
                            onChosen: function(k) { page.mm.setCamera("camera", k) } }
                    Menu2 { title: "Resolution"; items: camCard.cam.sizes; currentKey: camCard.cam.size
                            onChosen: function(k) { page.mm.setCamera("size", k) } }
                    Menu2 { title: "Aspect Ratio"; items: camCard.cam.aspects; currentKey: camCard.cam.aspect
                            onChosen: function(k) { page.mm.setCamera("aspect", k) } }
                    Menu2 { title: "Frame Rate"; items: camCard.cam.fps_choices; currentKey: camCard.cam.fps
                            onChosen: function(k) { page.mm.setCamera("fps", k) } }
                    Buttons {
                        Btn { kind: "success"; label: "Start Camera"; enabled: !camCard.camState.active && !page.s.camera_starting
                              onClicked: page.mm.startCamera() }
                        Btn { kind: "danger"; label: "Stop Camera"; enabled: !!camCard.camState.active
                              onClicked: page.mm.stopCamera() }
                        Btn { kind: "neutral"; label: "Refresh Cameras"; enabled: !page.s.camera_listing; onClicked: page.mm.refreshCameras() }
                        Btn { label: "Open OBS + Virtual Camera"; onClicked: page.mm.openObs() }
                    }
                    InfoGrid { rows: [
                        { label: Ui.tr("Camera Status"), value: (page.s.camera_state || {}).text, style: (page.s.camera_state || {}).style },
                        { label: Ui.tr("OBS Virtual Camera"), value: page.s.camera_obs }
                    ] }
                    Note { text: Ui.tr("1. Connect the phone, then press Start Camera (a window titled \"TDitbam Phone Camera\" opens)\n"
                                       + "2. Press Open OBS + Virtual Camera\n"
                                       + "3. In OBS add Sources > Window Capture > [scrcpy.exe]: TDitbam Phone Camera\n"
                                       + "4. In Discord, Zoom or Meet choose \"OBS Virtual Camera\" as the camera") }
                    Note { text: Ui.tr("Keep the camera window open (it may be behind other windows, but not minimized). "
                                       + "Camera mirroring needs Android 12 or newer. The microphone keeps running separately. "
                                       + "OBS is only needed when other apps must see the phone as a webcam.") }
                }
            }

            ScrollPage {
                Card {
                    width: parent.width
                    readonly property var d: page.s.deps || ({})
                    SectionHeading { title: "Dependencies"; subtitle: "adb and scrcpy are used from this PC; nothing else is installed." }
                    InfoGrid { rows: [
                        { label: "adb.exe", value: (page.s.deps || {}).adb },
                        { label: "scrcpy.exe", value: (page.s.deps || {}).scrcpy },
                        { label: Ui.tr("scrcpy files"), value: (page.s.deps || {}).files }
                    ] }
                    Buttons {
                        Btn { kind: "neutral"; label: "Choose adb.exe"; onClicked: page.mm.browseTool("adb") }
                        Btn { kind: "neutral"; label: "Choose scrcpy.exe"; onClicked: page.mm.browseTool("scrcpy") }
                        Btn { label: "Download scrcpy (GitHub)"; onClicked: page.mm.downloadScrcpy() }
                        Btn { kind: "neutral"; label: "Check Again"; onClicked: page.mm.command("detect_dependencies") }
                    }
                    Note { visible: text.length > 0; text: (page.s.download || {}).text || ""; style: (page.s.download || {}).style || "muted" }
                    Note { text: Ui.tr("Official source:") + " " + page.mm.scrcpyRepository + " — "
                                 + Ui.tr("the Windows package includes adb and scrcpy-server. ADB docs: https://developer.android.com/tools/adb") }
                }
                Card {
                    width: parent.width
                    RowLayout {
                        width: parent.width
                        Text { Layout.fillWidth: true; text: Ui.tr("Error Log"); color: Theme.text; font.bold: true; font.pixelSize: Theme.boldSize }
                        AppButton { kind: "ghost"; implicitHeight: 28; label: "Clear"; onClicked: page.mm.clearLog() }
                    }
                    LogView { width: parent.width; height: 180; model: page.mm.logModel; onClearRequested: page.mm.clearLog() }
                }
            }
        }
    }
}
