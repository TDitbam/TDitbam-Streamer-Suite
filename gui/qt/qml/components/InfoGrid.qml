import QtQuick
import QtQuick.Layouts

// Two-column label/value grid. ``rows``: [{label, value, style?}] (labels already translated).
GridLayout {
    property var rows: []
    columns: 2
    columnSpacing: 10
    rowSpacing: 2
    width: parent ? parent.width : implicitWidth
    Repeater {
        model: parent.rows.length * 2
        delegate: Text {
            required property int index
            readonly property var row: parent.rows[Math.floor(index / 2)]
            readonly property bool isLabel: index % 2 === 0
            text: row ? (isLabel ? row.label : (row.value === undefined || row.value === "" ? "—" : String(row.value))) : ""
            color: isLabel ? Theme.muted : (row && row.style ? Theme.styleColor(row.style) : Theme.text)
            font.family: Theme.fontFamily
            font.pixelSize: isLabel ? Theme.smallSize : Theme.bodySize
            wrapMode: isLabel ? Text.NoWrap : Text.WrapAnywhere
            Layout.alignment: Qt.AlignTop
            Layout.fillWidth: !isLabel
            Layout.maximumWidth: isLabel ? 210 : -1
            elide: isLabel ? Text.ElideRight : Text.ElideNone
        }
    }
}
