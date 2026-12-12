import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import StreamerSuite
import "../components"

ScrollView {
    id: tab
    readonly property var cs: Backend.cpuStability
    readonly property var s: cs.state
    clip: true
    contentWidth: availableWidth

    ColumnLayout {
        width: tab.availableWidth - 16
        x: 8
        spacing: 8
        SectionHeading { Layout.fillWidth: true; title: "CPU Stability Engine"; subtitle: "AC frequency capping. Actual clocks remain dynamic." }
        Text { Layout.fillWidth: true; text: tab.s.info || ""; color: Theme.text; font.pixelSize: Theme.bodySize; wrapMode: Text.WordWrap }

        RowLayout {
            Layout.fillWidth: true
            AppComboBox { Layout.fillWidth: true; items: tab.s.modes || []; currentKey: tab.s.mode; enabled: !tab.s.busy
                          onPicked: function(key) { tab.cs.setMode(key) } }
            AppComboBox { Layout.fillWidth: true; items: tab.s.affinities || []; currentKey: tab.s.affinity
                          enabled: !!tab.s.affinity_enabled && !tab.s.busy; onPicked: function(key) { tab.cs.setAffinity(key) } }
            AppSwitch { label: "Synchronize P-Core and E-Core"; checked: !!tab.s.sync; enabled: !!tab.s.sync_enabled && !tab.s.busy
                        onToggled: tab.cs.setSync(checked) }
        }

        GridLayout {
            Layout.fillWidth: true
            columns: 3
            columnSpacing: 10
            rowSpacing: 4
            Repeater {
                // Integer model: delegates (and a focused text field) survive
                // the 1.5 s sample updates; values are looked up by index.
                model: (tab.s.fields || []).length
                delegate: Item {
                    required property int index
                    readonly property var modelData: tab.s.fields[index]
                    Layout.columnSpan: 3
                    Layout.fillWidth: true
                    implicitHeight: 38
                    RowLayout {
                        anchors.fill: parent
                        Text { Layout.preferredWidth: 300; text: modelData.title; color: Theme.text; elide: Text.ElideRight }
                        AppTextField {
                            Layout.preferredWidth: 100
                            text: modelData.value
                            enabled: modelData.enabled
                            validator: IntValidator { bottom: 0 }
                            onTextEdited: tab.cs.setField(modelData.key, text)
                        }
                        AppSlider {
                            Layout.fillWidth: true
                            visible: modelData.slider
                            from: 0
                            to: modelData.max || 1
                            stepSize: 1
                            value: modelData.slider_value || 0
                            enabled: !!modelData.slider_enabled
                            onMoved: tab.cs.setField(modelData.key, Math.round(value))
                        }
                        Item { Layout.fillWidth: true; visible: !modelData.slider }
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            AppComboBox {
                id: profileBox
                Layout.preferredWidth: 220
                editable: true
                items: tab.s.profiles || []
                currentKey: tab.s.profile_name
                onPicked: function(key) { tab.cs.loadProfile(key) }
                onEditTextChanged: tab.cs.setProfileName(editText)
                Component.onCompleted: editText = tab.s.profile_name || ""
            }
            AppComboBox { Layout.fillWidth: true; items: tab.s.plans || []; currentKey: tab.s.selected_plan
                          onPicked: function(key) { tab.cs.setPlan(key) } }
        }
        Flow {
            Layout.fillWidth: true
            spacing: 6
            AppButton { label: "Recalculate Frequency"; enabled: !tab.s.busy; onClicked: tab.cs.recalculate() }
            AppButton { label: "Apply Settings"; enabled: !tab.s.busy; onClicked: tab.cs.apply() }
            AppButton { label: "Restore Settings"; enabled: !tab.s.busy; onClicked: tab.cs.restore() }
            AppButton { label: "Save Profile"; enabled: !tab.s.busy; onClicked: tab.cs.saveProfile() }
        }
        RowLayout {
            Layout.fillWidth: true
            AppButton { label: "Restore Windows defaults"; enabled: !tab.s.busy; onClicked: tab.cs.restoreWindowsDefaults() }
            AppSwitch { label: "Apply game core and priority rules"; checked: !!tab.s.manage_games; enabled: !tab.s.busy
                        onToggled: tab.cs.setGameManagement(checked) }
            Item { Layout.fillWidth: true }
        }
        Note { Layout.fillWidth: true; text: tab.s.reset_status || ""; style: "text" }
        AppSwitch { label: "Auto Apply on Startup"; checked: !!tab.s.startup; enabled: !tab.s.busy
                    onToggled: tab.cs.setStartup(checked) }
        RowLayout {
            Layout.fillWidth: true
            Text { text: Ui.tr("MSI Afterburner log (.hml)"); color: Theme.text }
            AppTextField { Layout.fillWidth: true; hint: "Select an MSI Afterburner HML log"; text: tab.s.sensor_file || ""
                           onTextEdited: tab.cs.setSensorFile(text) }
            AppButton { kind: "neutral"; label: "Browse"; onClicked: tab.cs.browseTelemetry() }
        }
        Text { Layout.fillWidth: true; text: tab.s.monitor || ""; color: Theme.text; font.pixelSize: Theme.smallSize; wrapMode: Text.WordWrap }
        Text { text: Ui.tr("Operation Log"); color: Theme.text }
        LogView { Layout.fillWidth: true; Layout.preferredHeight: 110; model: tab.cs.logModel; monospace: false; allowClear: false }
        Item { height: 8; width: 1 }
    }
}
