import QtQuick
import QtQuick.Controls.Basic

// ComboBox over a list of {key, label} objects (or plain strings).
ComboBox {
    id: control
    property var items: []
    property var currentKey
    signal picked(var key)
    readonly property bool plainItems: items.length > 0 && typeof items[0] !== "object"
    // Bindings to a Python snapshot hand over a fresh array on every state
    // change; only reset the model when the content really differs so an
    // open popup is never closed by an unrelated update.
    property string _itemsJson: ""
    onItemsChanged: {
        var json = JSON.stringify(items)
        if (json !== _itemsJson) { _itemsJson = json; model = items }
    }
    Component.onCompleted: if (_itemsJson === "") { _itemsJson = JSON.stringify(items); model = items }
    textRole: plainItems ? "" : "label"
    valueRole: plainItems ? "" : "key"
    implicitHeight: Theme.controlHeight
    font.family: Theme.fontFamily
    font.pixelSize: Theme.bodySize
    currentIndex: indexOfKey(currentKey)
    function indexOfKey(key) {
        for (var i = 0; i < items.length; ++i) {
            var k = plainItems ? items[i] : items[i].key
            if (k === key || String(k) === String(key)) return i
        }
        return items.length ? 0 : -1
    }
    onActivated: function(index) {
        var key = plainItems ? items[index] : items[index].key
        picked(key)
        // Re-bind so a rejected change snaps back to the model value.
        currentIndex = Qt.binding(function() { return indexOfKey(currentKey) })
    }
    contentItem: Text {
        leftPadding: 10
        rightPadding: control.indicator.width + 6
        text: control.displayText
        font: control.font
        color: control.enabled ? Theme.text : Theme.muted
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    background: Rectangle {
        radius: 8
        color: control.enabled ? (control.hovered ? Theme.surfaceHover : Theme.surfaceAlt) : Theme.surface
        border.width: 1
        border.color: control.activeFocus ? Theme.accent : Theme.border
    }
    indicator: Text {
        x: control.width - width - 10
        y: (control.height - height) / 2
        text: "▾"
        color: Theme.muted
        font.pixelSize: 12
    }
    delegate: ItemDelegate {
        width: ListView.view ? ListView.view.width : control.width
        height: 32
        highlighted: control.highlightedIndex === index
        contentItem: Text {
            text: control.plainItems ? modelData : modelData.label
            color: Theme.text
            font: control.font
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle { color: highlighted ? Theme.accent : "transparent"; radius: 6 }
    }
    popup: Popup {
        y: control.height + 2
        width: control.width
        implicitHeight: Math.min(contentItem.implicitHeight + 8, 320)
        padding: 4
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: control.popup.visible ? control.delegateModel : null
            currentIndex: control.highlightedIndex
            ScrollIndicator.vertical: ScrollIndicator {}
        }
        background: Rectangle { color: Theme.surfaceAlt; radius: 8; border.color: Theme.border }
    }
}
