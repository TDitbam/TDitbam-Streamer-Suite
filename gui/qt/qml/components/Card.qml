import QtQuick

// Standard surface card. Content goes into the default property with padding.
Rectangle {
    id: card
    default property alias content: inner.data
    property int padding: 16
    property alias spacing: inner.spacing
    color: Theme.surface
    radius: Theme.radius
    border.width: 1
    border.color: Theme.border
    implicitHeight: inner.implicitHeight + padding * 2
    implicitWidth: inner.implicitWidth + padding * 2

    Column {
        id: inner
        x: card.padding
        y: card.padding
        width: card.width - card.padding * 2
        spacing: 8
    }
}
