import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import StreamerSuite
import "components"
import "dialogs"

ApplicationWindow {
    id: root
    title: "Streamer Suite"
    width: 1180
    height: 820
    minimumWidth: 1000
    minimumHeight: 700
    color: Theme.appBg
    // Shown from Python after setup (or kept hidden for Start Minimized).
    visible: false
    font.family: Theme.fontFamily
    font.pixelSize: Theme.bodySize

    readonly property var pages: [
        { page: "dashboard", title: "Dashboard", source: "pages/DashboardPage.qml" },
        { page: "chat", title: "Bot Live Chat", source: "pages/ChatPage.qml" },
        { page: "optimizer", title: "Optimizer", source: "pages/OptimizerPage.qml" },
        { page: "windowstools", title: "Windows Tools", source: "pages/WindowsToolsPage.qml" },
        { page: "mobilemic", title: "Phone", source: "pages/MobileMicPage.qml" },
        { page: "voicemic", title: "Voice to Mic", source: "pages/VoiceMicPage.qml" },
        { page: "assistant", title: "AI Assistant", source: "pages/AssistantPage.qml" },
        { page: "reminders", title: "Reminders", source: "pages/RemindersPage.qml" },
        { page: "calculator", title: "Calculator", source: "pages/CalculatorPage.qml" },
        { page: "shortcuts", title: "Shortcuts", source: "pages/ShortcutsPage.qml" },
        { page: "settings", title: "App Settings", source: "pages/SettingsPage.qml" }
    ]
    function pageIndex(name) {
        for (var i = 0; i < pages.length; ++i) if (pages[i].page === name) return i
        return 0
    }

    onClosing: function(close) {
        // The window close button hides to the tray (default) or exits.
        close.accepted = false
        Backend.closeRequested()
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // ------------------------------------------------------- sidebar
        Rectangle {
            Layout.fillHeight: true
            id: sidebar
            readonly property bool compact: !!Backend.settings.state.sidebar_collapsed
            Layout.preferredWidth: compact ? 66 : 218
            color: Theme.sidebar
            Column {
                id: brand
                x: 12; y: 22
                width: parent.width - 24
                spacing: 14
                Row {
                    spacing: 10
                    // Application icon (same artwork as icon.ico).
                    Image {
                        width: 42; height: 42
                        source: "images/app-icon.png"
                        sourceSize.width: 128; sourceSize.height: 128
                        fillMode: Image.PreserveAspectFit
                        smooth: true
                        mipmap: true
                        asynchronous: false
                    }
                    Column {
                        anchors.verticalCenter: parent.verticalCenter
                        visible: !sidebar.compact
                        Text { text: "STREAMER SUITE"; color: Theme.text; font.bold: true; font.pixelSize: Theme.boldSize }
                        Text { text: "VERSION " + Backend.version; color: Theme.muted; font.pixelSize: Theme.smallSize }
                    }
                }
                Item {
                    width: parent.width
                    height: 32
                    Text { x: 4; anchors.verticalCenter: parent.verticalCenter; visible: !sidebar.compact
                           text: Ui.tr("WORKSPACE"); color: Theme.muted; font.bold: true; font.pixelSize: 11 }
                    Rectangle {
                        id: foldButton
                        objectName: "foldSidebar"
                        width: 42; height: 32
                        radius: 8
                        anchors.right: parent.right
                        color: foldMouse.containsMouse ? Theme.surfaceHover : "transparent"
                        Image {
                            anchors.centerIn: parent
                            width: 20; height: 20
                            source: sidebar.compact ? "images/nav/unfold.png" : "images/nav/fold.png"
                            sourceSize.width: 96; sourceSize.height: 96
                            mipmap: true
                            opacity: foldMouse.containsMouse ? 1 : 0.7
                        }
                        MouseArea { id: foldMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: Backend.settings.toggleSidebar() }
                        ToolTip.visible: foldMouse.containsMouse
                        ToolTip.delay: 300
                        ToolTip.text: Ui.tr(sidebar.compact ? "Expand the menu" : "Fold the menu")
                        Accessible.role: Accessible.Button
                        Accessible.name: ToolTip.text
                    }
                }
            }
            Column {
                anchors.top: brand.bottom
                anchors.topMargin: 6
                x: 12
                width: parent.width - 24
                spacing: 2
                Repeater {
                    model: root.pages.slice(0, root.pages.length - 1)  // App Settings sits at the bottom
                    delegate: NavButton {
                        required property var modelData
                        width: parent.width
                        page: modelData.page
                        title: modelData.title
                        compact: sidebar.compact
                        active: Backend.currentPage === modelData.page
                        onActivated: function(name) { Backend.showPage(name) }
                    }
                }
            }
            Column {
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 14
                x: 12
                width: parent.width - 24
                spacing: 6
                AppButton {
                    width: parent.width
                    height: 38
                    kind: "ghost"
                    label: "Donate EasyDonate"
                    contentItem: Item {
                        Image { anchors.verticalCenter: parent.verticalCenter; width: 20; height: 20
                                x: sidebar.compact ? (parent.width - width) / 2 : 0
                                source: "images/nav/donate.png"; sourceSize.width: 96; sourceSize.height: 96; mipmap: true }
                        Text { x: 30; width: parent.width - 30; height: parent.height; visible: !sidebar.compact
                               text: Ui.tr("Donate EasyDonate"); color: "#F0A45D"; font.family: Theme.fontFamily
                               font.pixelSize: Theme.bodySize; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
                    }
                    leftPadding: sidebar.compact ? 0 : 12
                    rightPadding: leftPadding
                    ToolTip.visible: sidebar.compact && hovered
                    ToolTip.delay: 300
                    ToolTip.text: Ui.tr("Donate EasyDonate")
                    background: Rectangle { radius: 8; color: parent.hovered ? "#35261E" : "transparent"
                                            border.width: 1; border.color: "#8A4B20" }
                    onClicked: Backend.openUrl("https://easydonate.app/tditbam")
                }
                NavButton {
                    width: parent.width
                    page: "settings"
                    title: "App Settings"
                    compact: sidebar.compact
                    active: Backend.currentPage === "settings"
                    onActivated: function(name) { Backend.showPage(name) }
                }
            }
        }

        // ------------------------------------------------------- pages
        // Each page is created on its first visit and then kept alive, so
        // switching back (or restoring the window) never rebuilds anything.
        StackLayout {
            id: stack
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: root.pageIndex(Backend.currentPage)
            Repeater {
                id: loaders
                model: root.pages
                delegate: Loader {
                    required property var modelData
                    required property int index
                    property bool everShown: false
                    active: everShown || index === stack.currentIndex
                    // Set after loading (not from onActiveChanged) to avoid a binding loop.
                    onStatusChanged: if (status === Loader.Ready) everShown = true
                    asynchronous: index !== 0
                    source: modelData.source
                    onLoaded: if (index === stack.currentIndex) Backend.pageReady(modelData.page)
                    BusyIndicator {
                        anchors.centerIn: parent
                        running: parent.status === Loader.Loading
                        visible: running
                    }
                }
            }
        }
    }

    // ----------------------------------------------------- dialogs
    AppMessageDialog { id: messageDialog }
    SettingsSearchDialog {}
    Shortcut { sequence: "Ctrl+F"; onActivated: Backend.search.open() }

    // Scrolls to the found setting and frames it for a moment.
    Rectangle {
        id: pointer
        objectName: "searchPointer"
        parent: root.contentItem
        z: 10
        visible: opacity > 0
        opacity: 0
        color: "transparent"
        radius: 8
        border.width: 2
        border.color: Theme.warning
        SequentialAnimation {
            id: pointerFade
            PropertyAction { target: pointer; property: "opacity"; value: 1 }
            PauseAnimation { duration: 2200 }
            NumberAnimation { target: pointer; property: "opacity"; to: 0; duration: 400 }
        }
    }
    Timer {
        id: pointerSearch
        property string page
        property string text
        property int tries
        interval: 80
        repeat: true
        function shown(item) {
            if (!item || !item.visible)
                return null
            if (item.width > 0 && typeof item.text === "string" && (item.text === text || item.text.indexOf(text + " (") === 0))
                return item
            for (var i = 0; i < item.children.length; ++i) {
                var hit = shown(item.children[i])
                if (hit)
                    return hit
            }
            return null
        }
        onTriggered: {
            var loader = loaders.itemAt(root.pageIndex(page))
            var item = loader && loader.status === Loader.Ready ? shown(loader.item) : null
            if (!item) {
                if (--tries <= 0)
                    stop()
                return
            }
            stop()
            for (var up = item.parent; up; up = up.parent)
                if (up.contentY !== undefined && up.contentHeight > up.height) {
                    var y = item.mapToItem(up.contentItem, 0, 0).y - 60
                    up.contentY = Math.max(0, Math.min(y, up.contentHeight - up.height))
                    break
                }
            var at = item.mapToItem(root.contentItem, 0, 0)
            pointer.x = at.x - 6
            pointer.y = at.y - 5
            pointer.width = Math.min(item.width, item.implicitWidth || item.width) + 12
            pointer.height = item.height + 10
            pointerFade.restart()
        }
    }
    Connections {
        target: Backend.search
        function onFound(page, text) {
            pointerFade.stop()
            pointer.opacity = 0
            pointerSearch.page = page
            pointerSearch.text = Ui.tr(text)
            pointerSearch.tries = 40
            pointerSearch.restart()
        }
    }

    FileDialog {
        id: fileDialog
        property int requestId: 0
        onAccepted: Backend.answerFile(requestId, selectedFile.toString())
        onRejected: Backend.answerFile(requestId, "")
    }
    FolderDialog {
        id: folderDialog
        property int requestId: 0
        onAccepted: Backend.answerFile(requestId, selectedFolder.toString())
        onRejected: Backend.answerFile(requestId, "")
    }

    Connections {
        target: Backend
        function onDialogRequested(id, kind, title, text) { messageDialog.enqueue(id, kind, title, text) }
        function onFileDialogRequested(id, mode, title, filters) {
            if (mode === "folder") {
                folderDialog.requestId = id
                folderDialog.title = title
                folderDialog.open()
            } else {
                fileDialog.requestId = id
                fileDialog.title = title
                fileDialog.nameFilters = filters.length ? filters : ["All files (*)"]
                var save = mode.indexOf("save:") === 0
                fileDialog.fileMode = save ? FileDialog.SaveFile : FileDialog.OpenFile
                if (save) fileDialog.selectedFile = fileDialog.currentFolder + "/" + encodeURIComponent(mode.slice(5))
                fileDialog.open()
            }
        }
    }
}
