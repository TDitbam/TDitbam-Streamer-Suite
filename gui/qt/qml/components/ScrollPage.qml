import QtQuick
import QtQuick.Controls.Basic

// Vertically scrolling page body; content is laid out in a Column.
ScrollView {
    id: scroll
    default property alias content: column.data
    clip: true
    contentWidth: availableWidth
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
    Column {
        id: column
        x: Theme.pagePad
        width: scroll.availableWidth - Theme.pagePad * 2
        spacing: 10
        bottomPadding: 16
    }
}
