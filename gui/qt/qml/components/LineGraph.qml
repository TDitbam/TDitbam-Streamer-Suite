import QtQuick
import QtQuick.Shapes

// Lightweight 0-100 % history graph: two polylines, no shaders or effects.
// Geometry is rebuilt only when the history arrays change (2 Hz).
Item {
    id: graph
    property var seriesA: []
    property var seriesB: []
    property color colorA: "#28a745"
    property color colorB: "#f0ad4e"
    property int capacity: 120

    function points(series) {
        var result = []
        var n = series ? series.length : 0
        if (n < 2) return result
        var step = width / Math.max(1, capacity - 1)
        var offset = (capacity - n) * step
        for (var i = 0; i < n; ++i)
            result.push(Qt.point(offset + i * step, height - (Math.max(0, Math.min(100, series[i])) / 100) * height))
        return result
    }

    Repeater {
        model: 3
        Rectangle { required property int index; width: graph.width; height: 1; y: graph.height * (index + 1) / 4
                    color: Theme.border; opacity: 0.6 }
    }
    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: graph.colorA; strokeWidth: 2; fillColor: "transparent"
            PathPolyline { path: graph.points(graph.seriesA) }
        }
        ShapePath {
            strokeColor: graph.colorB; strokeWidth: 2; fillColor: "transparent"
            PathPolyline { path: graph.points(graph.seriesB) }
        }
    }
}
