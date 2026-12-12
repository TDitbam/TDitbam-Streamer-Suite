pragma Singleton
import QtQuick
import StreamerSuite

// Translation helper. ``strings`` is converted from Python once per language
// change; every tr() lookup afterwards is a plain JS property read.
QtObject {
    readonly property var strings: Backend.strings
    readonly property bool animations: Backend.animations
    readonly property int duration: animations ? 120 : 0

    function tr(text) {
        var value = strings[text]
        return value === undefined ? text : value
    }
}
