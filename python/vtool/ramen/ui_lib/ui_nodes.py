# Copyright (C) 2024 Louis Vottero louis.vot@gmail.com    All rights reserved.

import os
import uuid
import math

from collections import OrderedDict
from enum import Enum, IntEnum
from functools import partial

from .. import rigs_maya
from .. import rigs_crossplatform
from .. import rigs

from .. import util as util_ramen

from ...process_manager import process
from ... import util_math
from ... import util_file

from ... import util

from ... import qt

if not qt.is_batch():
    from ... import qt_ui
    BasicGraphicsView = qt_ui.BasicGraphicsView
    BasicGraphicsWindow = qt_ui.BasicGraphicsWindow
    GraphicsScene = qt.QGraphicsScene
    Frame = qt.QFrame
    GraphicsObject = qt.QGraphicsObject
    LibGraphicsItem = qt.QGraphicsItem
    GraphicsTextItem = qt.QGraphicsTextItem
    GraphicsPathItem = qt.QGraphicsPathItem
    SyntaxHighlighter = qt.QSyntaxHighlighter

    create_signal = qt.create_signal

else:
    qt_ui = None

    class BasicGraphicsView(object):
        pass

    class BasicGraphicsWindow(object):
        pass

    class GraphicsScene(object):
        pass

    class Frame(object):
        pass

    class GraphicsObject(object):
        pass

    class LibGraphicsItem(object):
        pass

    class GraphicsTextItem(object):
        pass

    class GraphicsPathItem(object):
        pass

    class SyntaxHighlighter(object):
        pass

    def create_signal(*args, **kwargs):
        pass

from ... import logger

log = logger.get_logger(__name__)

in_maya = util.in_maya
if in_maya:
    import re
    import maya.cmds as cmds
    from vtool.maya_lib import space
    from vtool.maya_lib import attr

in_unreal = util.in_unreal

from ... import unreal_lib

if in_unreal:

    import unreal
    from vtool.ramen import rigs_unreal

in_houdini = util.in_houdini
if in_houdini:
    from ... import houdini_lib

uuids = OrderedDict()
auto_update = True


class ItemType(IntEnum):
    SOCKET = 1
    WIDGET = 2
    PROXY = 3
    LINE = 4
    NODE = 10001
    JOINTS = 10002
    COLOR = 10003
    CURVE_SHAPE = 10004
    TRANSFORM_VECTOR = 10005
    PLATFORM_VECTOR = 10006
    STRING = 10007
    FOOTROLL_JOINTS = 10008
    QUADRUPED_JOINTS = 10009
    UNIFORM_CURVE_SHAPE = 10010
    RIG = 20002
    FKRIG = 20003
    IKRIG = 20004
    SPLINEIKRIG = 20005
    FOOTROLL_RIG = 20006
    IKRIG_QUADRUPED = 20007
    BENDYRIG = 20008
    WHEELRIG = 20010
    AIM_MULTI_AT_CURVE = 20020
    GET_SUB_CONTROLS = 21000
    GET_TRANSFORM = 21001
    GET_TRANSFORMS = 21002
    PARENT = 22000
    ANCHOR = 22001
    SWITCH = 22002
    SPACE_SWITCH = 22003
    DATA = 30002
    PRINT = 30003
    UNREAL_SKELETAL_MESH = 30004
    BUNDLE = 30005
    INPUT = 30006
    OUTPUT = 30007
    REROUTE = 30008


class SocketType(object):
    IN = 'in'
    OUT = 'out'
    TOP = 'top'


class NodeWindow(BasicGraphicsWindow):
    title = 'RAMEN'

    def __init__(self, parent=None):

        super(NodeWindow, self).__init__(parent)
        self.setWindowTitle('Ramen')

    def sizeHint(self):
        return qt.QtCore.QSize(800, 800)

    def _define_main_view(self):

        self.main_view_class = NodeViewDirectory()
        self.main_view = self.main_view_class.node_view

    def _build_widgets(self):

        self.side_menu = SideMenu()
        self.main_layout.addWidget(self.side_menu)

        self.side_menu.hide()

    def focusNextPrevChild(self, next_focus):
        # this helps insure that focus doesn't drift when hitting tab
        return False

    def set_auto_update(self, bool_value):
        global auto_update
        auto_update = bool_value


class NodeDirectoryWindow(NodeWindow):

    def __init__(self, parent=None):
        super(NodeDirectoryWindow, self).__init__(parent)
        self.directory = None

    def set_directory(self, directory):
        self.directory = directory
        self.main_view_class.set_directory(directory)


class NodeGraphicsView(BasicGraphicsView):

    def __init__(self, parent=None, base=None):
        self.base = base
        super(NodeGraphicsView, self).__init__(parent)

        self.prev_position = None
        self.prev_offset = 0
        self._cache = None
        self._zoom = 1
        self._zoom_in_factor = 0.85
        self._zoom_out_factor = 1.0 / self._zoom_in_factor
        self._zoom_min = 0.05
        self._zoom_max = 3.0

        self._cancel_context_popup = False
        self.drag = False
        self.alt_drag = False

        self._event_item = None
        self.right_click = False
        self.drag_accum = 0
        self._build_context_menu_later = False

        if qt.is_pyside6():
            self.setRenderHints(qt.QPainter.Antialiasing)
        else:
            self.setRenderHints(qt.QPainter.Antialiasing |
                            qt.QPainter.HighQualityAntialiasing)

        brush = qt.QBrush()
        brush.setColor(qt.QColor(15, 15, 15, 1))
        self.setBackgroundBrush(brush)

        self.setHorizontalScrollBarPolicy(qt.QtCore.Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(qt.QtCore.Qt.ScrollBarAlwaysOff)

        self.alt_scene = None

    def drawBackground(self, painter, rect):

        size = 40

        pixmap = qt.QPixmap(size, size)
        pixmap.fill(qt.QtCore.Qt.transparent)

        pix_painter = qt.QPainter(pixmap)
        pix_painter.setBrush(qt.QColor.fromRgbF(.15, .15, .15, 1))

        pen = qt.QPen()
        pen.setStyle(qt.Qt.NoPen)
        pix_painter.setPen(pen)
        pix_painter.drawRect(0, 0, size, size)

        pen = qt.QPen()
        pen.setColor(qt.QColor.fromRgbF(0, 0, 0, .6))
        pen.setStyle(qt.Qt.SolidLine)

        middle = size * .5

        if self._zoom >= 2.5:
            pen.setWidth(1.5)
            pix_painter.setPen(pen)

            offset = 2

            pix_painter.drawLine(middle - offset, middle, middle + offset, middle)
            pix_painter.drawLine(middle, middle - offset, middle, middle + offset)

        if self._zoom >= .75 and self._zoom < 2.5:
            pen.setWidth(3)
            pix_painter.setPen(pen)
            pix_painter.drawPoint(qt.QtCore.QPointF(middle, middle))

        pix_painter.end()

        painter.fillRect(rect, pixmap)

        return True

    def drawForeground(self, painter, rect):

        text = ''

        if util.in_unreal:
            text = 'No Control Rig Open in Unreal'
            current_rig = unreal_lib.graph.get_current_control_rig()
            if current_rig:
                text = str(current_rig.get_full_name())
                text = text.split('.')[0]
                text = text.split()[-1]

        if text:
            painter.resetTransform()
            painter.setPen(qt.Qt.gray)

            font = qt.QFont()
            font.setPointSize(8)
            painter.setFont(font)

            painter.drawText(20, 40, text)

        return True

    def _build_vetala_lib(self):
        created = unreal_lib.graph.get_vetala_lib_created()

        if not created:
            unreal_lib.graph.build_vetala_lib()

    def _define_main_scene(self):

        if hasattr(self, 'main_scene') and self.main_scene:
            self.main_scene.clear()

        self.main_scene = NodeScene(self.base)

        self.main_scene.setObjectName('main_scene')

        self.setScene(self.main_scene)

        # small scene size helps the panning
        self.main_scene.setSceneRect(0, 0, 1, 1)

        self.setResizeAnchor(qt.QGraphicsView.AnchorViewCenter)

    def _set_main_scene(self, scene):

        self.alt_scene = self.scene()

        self.main_scene = scene

        self.main_scene.setObjectName('main_scene')

        self.setScene(self.main_scene)

        # small scene size helps the panning
        self.main_scene.setSceneRect(0, 0, 1, 1)

        self.setResizeAnchor(qt.QGraphicsView.AnchorViewCenter)

    def keyPressEvent(self, event):

        if not self.main_scene.editing_text:

            items = self.main_scene.selectedItems()

            if event.modifiers() == qt.QtCore.Qt.ControlModifier and event.key() == qt.QtCore.Qt.Key_D:
                new_items = []
                for item in items:

                    if is_input_node(item.base) or is_output_node(item.base):
                        continue

                    new_item = self.duplicate_rig_node(item)
                    new_items.append(new_item)

                for item in new_items:
                    item.graphic.setSelected(True)

            if event.key() == qt.Qt.Key_F:
                if not self.main_scene.editing_text:
                    if items:
                        self.main_scene.center_on(items[0])
                    else:
                        self.main_scene.center()

            if event.key() == qt.Qt.Key_Delete:
                self.base.delete(items)

            if event.key() == qt.Qt.Key_Tab:
                self._build_context_menu(None)

            if event.key() == qt.Qt.Key_U or event.key() == qt.Qt.Key_PageUp:
                self._set_main_scene(self.alt_scene)

            if event.key() == qt.Qt.Key_I:
                if items:
                    item = items[0]
                    if type(item) == BundleGraphicsItem:
                        self._set_main_scene(item.bundle_scene)

            # B for bundle
            if event.key() == qt.Qt.Key_B:

                self.base.add_rig_item(ItemType.BUNDLE)

                items = self.base.items
                nodes = get_node_eval_order(items)

                handle_unreal_evaluation(nodes)
                handle_unreal_bundles(nodes)

            # apex style sub network hotkey
            if event.modifiers() == qt.QtCore.Qt.ShiftModifier and event.key() == qt.QtCore.Qt.Key_C:
                self.base.add_rig_item(ItemType.BUNDLE)

        super(NodeGraphicsView, self).keyPressEvent(event)
        return True

    def _get_mouse_pos(self, event):
        if qt.is_pyside6():
            mouse_pos = event.scenePosition()
            mouse_pos = mouse_pos.toPoint()
        else:
            mouse_pos = event.pos()

        return mouse_pos

    def _graph_zoom(self, event, mouse_position=None, mouse_position_delta=None):

        if mouse_position is None:
            mouse_position = self._get_mouse_pos(event)
        if mouse_position_delta is not None:
            mouse_position += mouse_position_delta

        scene_mouse_pos = qt.QtCore.QPointF(self.mapToScene(mouse_position))

        self.setTransform(qt.QTransform().scale(self._zoom, self._zoom))
        self.main_scene.zoom = self._zoom

        new_scene_mouse_pos = qt.QtCore.QPointF(self.mapToScene(mouse_position))

        delta = scene_mouse_pos - new_scene_mouse_pos

        current_center = qt.QtCore.QPointF(self.mapToScene(self.rect().center()))
        self.main_scene.center_on_position(current_center + delta)

        self.drag_accum = 1000
        self._handle_item_zoom()

    def _graph_zoom_locked(self, start_mouse_pos, start_scene_pos):
        self.setTransform(qt.QTransform().scale(self._zoom, self._zoom))
        self.main_scene.zoom = self._zoom

        new_scene_pos = self.mapToScene(start_mouse_pos)

        delta = start_scene_pos - new_scene_pos

        current_center = self.mapToScene(self.rect().center())
        self.main_scene.center_on_position(current_center + delta)

        self.drag_accum = 1000
        self._handle_item_zoom()

    def wheelEvent(self, event):
        """
        Zooms the QGraphicsView in/out.

        """

        mouse_pos = self._get_mouse_pos(event)

        item = self.itemAt(mouse_pos)
        item_string = str(item)

        if item_string.find('widget=QComboBoxPrivateContainer') > -1:
            return super(NodeGraphicsView, self).wheelEvent(event)

        zoom_factor = None

        if qt.is_pyside6():
            delta = event.angleDelta().y()
        else:
            delta = event.delta()

        if delta < 0:
            zoom_factor = self._zoom_in_factor
            zoom_factor_reciprical = self._zoom_out_factor
        if delta > 0:
            zoom_factor = self._zoom_out_factor
            zoom_factor_reciprical = self._zoom_in_factor
        if delta == 0:
            return True

        new_zoom = self.transform().m11() * zoom_factor

        if new_zoom <= self._zoom_min:
            new_zoom = self._zoom_min

        if new_zoom >= self._zoom_max:
            new_zoom = self._zoom_max

        if new_zoom == self._zoom:
            return
        else:
            self._zoom = new_zoom

        delta = event.angleDelta().y() if qt.is_pyside6() else event.delta()

        if delta == 0:
            return True
        elif delta < 0:
            zoom_factor = self._zoom_in_factor
        else:
            zoom_factor = self._zoom_out_factor

        current_zoom = self.transform().m11()
        new_zoom = max(self._zoom_min, min(current_zoom * zoom_factor, self._zoom_max))

        self._graph_zoom(zoom_factor_reciprical, mouse_pos)

        return True

    def mousePressEvent(self, event):

        if util.in_houdini:
            self.setFocus(qt.QtCore.Qt.MouseFocusReason)
        mouse_pos = event.pos()
        item = self.itemAt(mouse_pos)
        self._event_item = item

        if event.button() == qt.QtCore.Qt.MiddleButton or event.button() == qt.QtCore.Qt.RightButton:
            self.setDragMode(qt.QGraphicsView.NoDrag)
            self.prev_position = event.pos()
            if event.modifiers() == qt.QtCore.Qt.AltModifier and event.button() == qt.QtCore.Qt.RightButton:
                self.alt_drag = True
            else:
                self.drag = True

        if event.modifiers() == qt.QtCore.Qt.AltModifier and event.button() == qt.QtCore.Qt.RightButton:
            self._zoom_start_mouse_pos = event.pos()
            self._zoom_start_scene_pos = self.mapToScene(event.pos())
            self._is_alt_right_dragging = True
            event.accept()
            return

        if event.button() == qt.QtCore.Qt.RightButton:
            self.right_click = True

            if type(item) != BundleGraphicsItem:
                return True

        if event.button() == qt.QtCore.Qt.MiddleButton:
            return True

        elif event.button() == qt.QtCore.Qt.LeftButton:
            self.setDragMode(qt.QGraphicsView.RubberBandDrag)

        return super(NodeGraphicsView, self).mousePressEvent(event)

    def mouseMoveEvent(self, event):

        if self.drag:
            self.setCursor(qt.QtCore.Qt.SizeAllCursor)
            offset = self.prev_position - event.pos()

            distance = util_math.get_distance_2D([self.prev_position.x(), self.prev_position.y()],
                                                 [event.pos().x(), event.pos().y()])
            self.drag_accum += distance
            self.prev_position = event.pos()

            transform = self.transform()
            offset_x = offset.x() / transform.m11()
            offset_y = offset.y() / transform.m22()
            self.main_scene.setSceneRect(self.main_scene.sceneRect().translated(offset_x, offset_y))

            return True

        if self.alt_drag:
            self.setCursor(qt.QtCore.Qt.SizeAllCursor)
            offset = self.prev_position - event.pos()

            offset = offset.x()
            zoom_factor = 1
            in_factor = .9
            out_factor = 1.0 / in_factor

            if offset > self.prev_offset:
                zoom_factor = in_factor
            if offset < self.prev_offset:
                zoom_factor = out_factor

            self._zoom = self.transform().m11() * zoom_factor

            if self._zoom <= self._zoom_min:
                self._zoom = self._zoom_min

            if self._zoom >= self._zoom_max:
                self._zoom = self._zoom_max

            self._graph_zoom_locked(self._zoom_start_mouse_pos, self._zoom_start_scene_pos)

            self.prev_offset = offset

            return True

        return super(NodeGraphicsView, self).mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):

        event_item = self._event_item
        self._event_item = None

        if self.drag:
            self.drag = False

            self.setCursor(qt.QtCore.Qt.ArrowCursor)
            self.setDragMode(qt.QGraphicsView.RubberBandDrag)

            if event_item:
                self._cancel_context_popup = True
                return True
            else:
                for item in self.base.items:
                    if item.item_type == ItemType.LINE:
                        if item.graphic._follow_mouse:
                            self._cancel_context_popup = True
                            return True

        if self.alt_drag:
            self.setCursor(qt.QtCore.Qt.ArrowCursor)
            self.setDragMode(qt.QGraphicsView.RubberBandDrag)
            self.alt_drag = False
            self._cancel_context_popup = True

        if self.right_click:
            self._cancel_context_popup = False
            if abs (self.drag_accum) > 30:
                self._cancel_context_popup = True

            # better for linux to build the context menu after mouse release
            if self._build_context_menu_later:
                self._build_context_menu(event)

            self.right_click = False
            self._build_context_menu_later = False

        self.drag_accum = 0
        return super(NodeGraphicsView, self).mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        super(NodeGraphicsView, self).mouseDoubleClickEvent(event)

        mouse_pos = event.pos()
        item = self.itemAt(mouse_pos)

        if type(item) == BundleGraphicsItem:
            self._set_main_scene(item.bundle_scene)
            return True

    def contextMenuEvent(self, event):
        result = super(NodeGraphicsView, self).contextMenuEvent(event)

        if self._cancel_context_popup:
            self._cancel_context_popup = False
            return True
        else:
            if util.is_linux():
                self._build_context_menu_later = True
            else:
                self._build_context_menu(event)

        return True

    def _build_context_menu(self, event=None):
        self.menu = qt_ui.BasicMenu()

        item_action_dict = {}

        self.store_action = qt.QAction('Save', self.menu)
        self.rebuild_action = qt.QAction('Open', self.menu)
        self.menu.addAction(self.store_action)
        self.menu.addAction(self.rebuild_action)

        self.menu.addSeparator()

        for node_number in register_item:

            node_name = register_item[node_number].item_name
            node_path = register_item[node_number].path
            actions = self.menu.actions()

            # this can be updated later to create nested sub menus.
            # for now it only handles one level
            path_menu = None
            for action in actions:
                if action.menu() and action.text() == node_path:
                    path_menu = action.menu()
            if not path_menu:
                path_menu = self.menu.addMenu(node_path)
                # self.menu.addMenu(path_menu)

            item_action = qt.QAction(node_name)
            if path_menu:
                path_menu.addAction(item_action)
            else:
                self.menu.addAction(item_action)

            item_action_dict[item_action] = node_number

        self.menu.addSeparator()

        if event:
            action = self.menu.exec_(event.globalPos())

            pos = event.pos()
            pos = self.mapToScene(pos)
        else:
            global_pos = qt.QCursor.pos()
            self.menu.exec_(global_pos)
            view_pos = self.mapFromGlobal(global_pos)
            pos = self.mapToScene(view_pos)

        if action in item_action_dict:
            node_number = item_action_dict[action]
            self.base.add_rig_item(node_number, pos)

        if action == self.store_action:
            self.base.save()

        if action == self.rebuild_action:
            self.base.open()

    def _handle_item_zoom(self):
        for item in self.scene().items():
            if hasattr(item, "zoom_change"):
                item.zoom_change(self._zoom)

    def duplicate_rig_node(self, item):
        position = item.pos()

        new_position = [position.x() + 10, position.y() + 10]

        item_inst = self.base.add_rig_item(item.base.item_type, new_position)

        transfer_values(item.base, item_inst)

        return item_inst


class NodeView(object):

    def __init__(self):

        self.eval_step = 0

        if not qt.is_batch():
            self.node_view = NodeGraphicsView(base=self)
        else:
            self.node_view = None

        self.items = []
        self._cache = []

    def node_connect(self, line_item):
        source_socket = line_item.source
        target_socket = line_item.target
        connect_socket(source_socket, target_socket)

    def node_disconnect(self, source_socket, target_socket):
        disconnect_socket(source_socket, target_socket)

    def connect_sockets(self, source_item, source_name, target_item, target_name):

        line = NodeLine()

        source_socket = source_item.get_socket(source_name)
        target_socket = target_item.get_socket(target_name)

        if not source_socket:
            return

        if not target_socket:
            return

        line._source = source_socket
        line._target = target_socket

        source_socket.lines.append(line)
        target_socket.lines.append(line)

        line_count = len(source_socket.lines)
        line.number = line_count

        if line.graphic:

            target_node = target_socket.parent
            widget = target_node.get_widget(target_socket.name)
            if widget:
                widget.set_title_only(True)

            center_a = source_socket.graphic.get_center()
            center_b = target_socket.graphic.get_center()

            line.graphic._point_a = center_a
            line.graphic._point_b = center_b

            line.graphic.color = source_socket.graphic.color
            source_socket.check_draw_number()

            line.graphic.update_path()

        return line

    def _build_rig_item(self, item_dict):
        type_value = item_dict['type']
        uuid_value = item_dict['uuid']
        item_inst = register_item[type_value](uuid_value=uuid_value)

        uuids[uuid_value] = item_inst

        if item_inst:
            item_inst.load(item_dict)

            self.add_item(item_inst)

            if self.node_view:
                item_inst.graphic.setZValue(item_inst.graphic._z_value)

    def _build_bundle_item(self, item_dict):
        type_value = item_dict['type']
        uuid_value = item_dict['uuid']

        item_inst = register_item[type_value](uuid_value=uuid_value)
        uuids[uuid_value] = item_inst

        if item_inst:

            item_inst.load(item_dict)

            self.add_item(item_inst)
            item_inst.graphic.bundle_scene.view = self

            if not qt.is_batch():
                if self.node_view:
                    item_inst.graphic.setZValue(item_inst.graphic._z_value)

    def _build_line(self, item_dict):
        line_inst = NodeLine()
        line_inst.load(item_dict)

        scene = line_inst.target.graphic.scene()
        self.add_item(line_inst, scene)

    def _compare_cache(self, cache):

        if not self._cache and not cache:
            return True

        for current_dict, passed_dict in zip(self._cache, cache):
            if not util.compare_dict(current_dict, passed_dict):
                return False

        return True

    @util_ramen.decorator_auto_compile_off
    @util_ramen.decorator_undo('Delete Selected Nodes')
    def delete(self, items):

        items = filter_remove_input_output(items)

        result = self.remove(items)

        for item in result:
            item.delete()

    def remove(self, items):

        found = []

        for item in items:
            current_item = item
            if hasattr(current_item, 'base'):
                current_item = current_item.base

            if current_item in self.items:
                self.items.remove(current_item)
                found.append(current_item)

        return found

    def clear(self):
        self.items = []
        if self.node_view:
            self.node_view.main_scene.clear()

    def save(self):

        log.info('Save Nodes')

        found = []

        all_lines = []
        all_nodes = []
        for item in self.items:

            if not hasattr(item, 'item_type'):
                continue
            if not item.item_type:
                continue

            if item.item_type < ItemType.NODE:
                continue

            all_nodes.append(item)

            lines = []

            if hasattr(item, '_out_sockets'):
                for socket in item._out_sockets:
                    socket_lines = item._out_sockets[socket].lines
                    if socket_lines:
                        lines += socket_lines

            if lines:
                all_lines += lines

        for node in all_nodes:
            item_dict = node.store()
            found.append(item_dict)

        for line in all_lines:
            item_dict = line.store()
            found.append(item_dict)

        self._cache = found

        return found

    @util_ramen.decorator_auto_compile_off
    @util_ramen.decorator_undo('Open Graph')
    def open(self):

        watch = util.StopWatch()
        watch.start('Opening Graph')

        if not self._cache:
            watch.end()
            return

        item_dicts = self._cache

        self.clear()

        lines = []
        bundles = []

        for item_dict in item_dicts:

            if not item_dict:
                util.warning('Saved out item empty: %s, skipping load on item.' % item_dict)
                continue

            if len(item_dict) == 1:
                util.warning('Saved out item, only had one key: %s, skipping load on item.' % item_dict)
                continue
            type_value = item_dict['type']
            if type_value == ItemType.LINE:
                lines.append(item_dict)
            if type_value >= ItemType.NODE:
                if type_value == ItemType.BUNDLE:
                    bundles.append(item_dict)
                else:
                    self._build_rig_item(item_dict)

        for bundle in bundles:
            self._build_bundle_item(bundle)

        for line in lines:
            self._build_line(line)

        self.node_view.main_scene.center()

        util.show('%s items loaded' % len(item_dicts))
        watch.end()

    def add_item(self, item_inst, scene=None):

        if not scene:
            scene = self.node_view.main_scene

        if self.node_view:
            if hasattr(item_inst, 'base'):
                item_inst = item_inst.base
            scene.addItem(item_inst.graphic)

            self.items.append(item_inst)

    @util_ramen.decorator_auto_compile_off
    @util_ramen.decorator_undo('Open Graph')
    def add_rig_item(self, node_type, position=None):
        item_inst = None

        if not position:
            position = qt.QtCore.QPointF()

        if type(position) != qt.QtCore.QPointF:
            new_position = qt.QtCore.QPointF()

            new_position.setX(position[0])
            new_position.setY(position[1])
            position = new_position

        if node_type in register_item:
            item_inst = register_item[node_type]()

            if self.node_view:

                if item_inst.item_type == ItemType.BUNDLE:
                    scene = self.node_view.main_scene
                    items = scene.selectedItems()
                    selected_bundle = False
                    for item in items:
                        if item.base.item_type == ItemType.BUNDLE:
                            selected_bundle = True

                    if selected_bundle:
                        util.warning('Cannot bundle bundles.')
                    else:
                        self.add_item(item_inst)
                        if items:
                            center = scene.get_center(items)
                            position = center
                        item_inst.graphic.setPos(position)
                        item_inst.graphic.bundle_scene.view = self
                        item_inst._post_create()

                else:
                    self.add_item(item_inst)
                    item_inst.graphic.setPos(position)

                item_inst.graphic.setZValue(item_inst.graphic._z_value)

        self.node_view.main_scene.clearSelection()
        item_inst.graphic.setSelected(True)
        return item_inst


class NodeViewDirectory(NodeView):

    def set_directory(self, directory):

        self._cache = None
        self.directory = directory

        self.clear()
        self.open()

    def get_file(self):

        if not hasattr(self, 'directory'):
            return

        if not util_file.exists(self.directory):
            util_file.create_dir(self.directory)

        path = os.path.join(self.directory, 'ramen.json')

        return path

    def save(self, comment='Auto Saved', force=False):
        """
        Args:
            force (bool): If force is False then save will only happen if contents changed
        """

        orig_cache = self._cache

        super(NodeViewDirectory, self).save()

        if not force:
            if self._compare_cache(orig_cache):
                return

        filepath = self.get_file()

        util_file.set_json(filepath, self._cache, append=False, sort_keys=False)

        version = util_file.VersionFile(filepath)
        version.save(comment)

        util.show('Saved Ramen to: %s' % filepath)

        return filepath

    def open(self, filepath=None):
        self.eval_step = 0
        if self.node_view:
            self.node_view.main_scene.clear()
        if not filepath:
            filepath = self.get_file()
        if filepath and util_file.exists(filepath):
            self._cache = util_file.get_json(filepath)
        util.show('Loading %s' % filepath)
        super(NodeViewDirectory, self).open()

        if in_unreal:

            self.node_view._build_vetala_lib()


class NodeScene(GraphicsScene):

    def __init__(self, view=None):
        super(NodeScene, self).__init__()
        self.selection = None
        self.selectionChanged.connect(self._selection_changed)
        self.zoom = 1
        self.editing_text = False
        self.view = view

    def mouseMoveEvent(self, event):
        super(NodeScene, self).mouseMoveEvent(event)

        self._handle_reroute_socket_visiblity(event)

        if not self.selection:
            return True

        if self.selection and event.buttons() == qt.QtCore.Qt.LeftButton:
            scope = get_base(self.selection)
            update_node_positions(scope)

        if not self.selection or len(self.selection) == 1:
            return True

        if not event.buttons() == qt.QtCore.Qt.LeftButton:
            return True

        for item in self.selection:

            item = item.base

            sockets = item.get_all_sockets()

            visited = {}

            for socket_name in sockets:
                socket = sockets[socket_name]
                if socket_name in visited:
                    continue
                if hasattr(socket, 'lines'):
                    for line in socket.lines:
                        if line.source and line.target:
                            line.graphic.point_a = line.source.graphic.get_center()
                            line.graphic.point_b = line.target.graphic.get_center()

                visited[socket_name] = None

        return True

    def _handle_reroute_socket_visiblity(self, event):
        mouse_scene_pos = event.scenePos()

        hide_distance = 30

        for item in self.items():
            if not hasattr(item, 'base'):
                continue
            base = item.base
            if getattr(base, 'item_type', None) != ItemType.REROUTE:
                continue

            try:
                item_center = item.sceneBoundingRect().center()
            except Exception:
                item_center = item.scenePos()

            distance = util_math.get_distance_2D([mouse_scene_pos.x(), mouse_scene_pos.y()],
                                            [item_center.x(), item_center.y()])

            in_socket = getattr(base, 'in_socket', None)
            out_socket = getattr(base, 'out_socket', None)

            def socket_should_force_show(socket):
                if not socket or not hasattr(socket, 'graphic') or not socket.graphic:
                    return False
                try:
                    if socket.graphic.isUnderMouse():
                        return True
                except Exception:
                    pass
                if getattr(socket.graphic, 'new_line', None):
                    return True
                if getattr(socket.graphic, '_follow_mouse', False):
                    return True
                return False

            force_show = socket_should_force_show(in_socket) or socket_should_force_show(out_socket)

            if distance > hide_distance and not force_show:
                if in_socket and in_socket.graphic and in_socket.graphic.isVisible():
                    in_socket.graphic.hide()
                if out_socket and out_socket.graphic and out_socket.graphic.isVisible():
                    out_socket.graphic.hide()
            else:
                if in_socket and in_socket.graphic and not in_socket.graphic.isVisible():
                    in_socket.graphic.show()
                if out_socket and out_socket.graphic and not out_socket.graphic.isVisible():
                    out_socket.graphic.show()

    def _selection_changed(self):

        items = self.selectedItems()

        if items:
            self.selection = items
        else:
            self.selection = []

        if len(items) == 1:

            base_item = items[0].base

            base_item.rig.load()
            if not base_item.rig.is_valid():
                return

            base_item.rig.select()

    def get_center(self, items=None):
        if not items:
            items = self.items()

        found = []

        for item in items:
            if hasattr(item, 'base') and hasattr(item.base, 'rig'):

                item_pos = item.scenePos()

                found.append(item_pos)

        if not found:
            return

        total_pos = found[0]
        for pos in found[1:]:
            total_pos += pos

        total_pos = total_pos / len(found)

        return total_pos

    def center(self, items=None):

        if not items:
            return

        center = self.get_center(items)
        scene_rect = self.sceneRect()

        translation = center - scene_rect.center()
        self.setSceneRect(scene_rect.translated(translation))

    def center_on(self, item):
        item_pos = item.scenePos()
        scene_rect = self.sceneRect()
        translation = item_pos - scene_rect.center()

        self.setSceneRect(scene_rect.translated(translation))

    def center_on_position(self, position):

        scene_rect = self.sceneRect()
        translation = position - scene_rect.center()

        self.setSceneRect(scene_rect.translated(translation))


class SideMenu(Frame):

    def __init__(self, parent=None):
        super(SideMenu, self).__init__(parent)
        self.setObjectName('side_menu')
        self._build_widgets()

        self._items = []
        self._group_widgets = []

    def _build_widgets(self):
        # Frame.
        self.setFixedWidth(200)

        self.main_layout = qt.QVBoxLayout(self)
        self.main_layout.setAlignment(qt.Qt.AlignCenter)

    def _clear_widgets(self):
        for widget in self._group_widgets:
            self.main_layout.removeWidget(widget)
            widget.deleteLater()

        self._group_widgets = []

    @property
    def items(self):
        return self._items

    @items.setter
    def items(self, items):
        self._items = items

        self._clear_widgets()

        for item in self._items:
            name = item.name

            group = qt_ui.Group(name)
            self.main_layout.addWidget(group)
            self._group_widgets.append(group)

            if hasattr(item, '_rig'):

                rig_class = item._rig
                node_attributes = rig_class.get_node_attributes()

                for attribute in node_attributes:

                    value, attr_type = rig_class.get_node_attribute(attribute)

                    if attr_type == rigs.AttrType.STRING:
                        string_attr = qt_ui.GetString(attribute)
                        string_attr.set_text(value)
                        group.main_layout.addWidget(string_attr)

#--- Attributes


class AttributeItem(object):
    item_type = None

    name = None
    value = None
    data_type = None

    def __init__(self, graphic=None):

        self._name = None
        self._value = None
        self._data_type = None
        self.graphic = graphic
        if self.graphic:
            self.graphic.base = self
        self.parent = None

    def _get_value(self):
        if self._value == None and self.graphic:
            graphic_value = self.graphic.get_value()
            if graphic_value != None:
                self._value = graphic_value
        return self._value

    def _set_value(self, value):

        self._value = value

        if self.graphic:
            self.graphic.set_value(value)

    def _set_name(self, name):
        self._name = name
        if self.graphic:
            self.graphic.set_name(name)

    @property
    def value(self):
        return self._get_value()

    @value.setter
    def value(self, value):
        if hasattr(self, 'blockSignals'):
            self.blockSignals(True)

        self._set_value(value)

        if hasattr(self, 'blockSignals'):
            self.blockSignals(False)

    @property
    def name(self):
        return self._name

    @name.setter
    def name(self, name):
        self._set_name(name)

    @property
    def data_type(self):
        return self._data_type

    @data_type.setter
    def data_type(self, data_type):
        self._data_type = data_type

    def set_graphic(self, item_inst):
        if not qt.is_batch():
            self.graphic = item_inst
            self.graphic.base = self

    def set_title_only(self, bool_value):
        if not self.graphic:
            return

        self.graphic.set_title_only(bool_value)

    def store(self):

        item_dict = OrderedDict()
        if self.graphic:
            self.item_type = self.graphic.item_type
        else:
            item_dict['type'] = self.item_type

        return item_dict

    def load(self, item_dict):
        pass

    def set_parent(self, parent_item):
        if hasattr(parent_item, 'base'):
            parent_item = parent_item.base

        self.parent = parent_item

        if self.graphic:
            self.graphic.setParentItem(parent_item.graphic)

            if hasattr(parent_item.graphic, 'node_width'):
                self.graphic.node_width = parent_item.graphic.node_width

    def get_parent(self):
        return self.parent
        """
        if not self.graphic:
            return

        return self.graphic.parentItem().base
        """


class AttributeGraphicItem(GraphicsObject):
    item_type = ItemType.WIDGET
    changed = create_signal(object, object)

    def __init__(self, parent=None, width=80, height=16):
        self.base = None
        self.value = None
        self.name = None
        self.nice_name = ''
        self.title_only = False
        self.title_show = True
        super(AttributeGraphicItem, self).__init__(parent)

    def _convert_to_nicename(self, name):

        name = name.replace('_', ' ')
        name = name.title()

        return name

    def get_value(self):
        return self.value

    def set_value(self, value):
        self.value = value

    def set_name(self, name):
        self.nice_name = self._convert_to_nicename(name)
        self.name = name

    def set_title_only(self, bool_value):
        self.title_only = bool_value


class GraphicTextItem(GraphicsTextItem):

    edit = create_signal(object)
    before_text_changed = create_signal()
    after_text_changed = create_signal()
    send_change = create_signal()
    tab_pressed = create_signal()
    backtab_pressed = create_signal()

    def __init__(self, text=None, parent=None, rect=None):
        self._allow_focus_in = True
        super(GraphicTextItem, self).__init__(text, parent)
        self.rect = rect
        self.setFlag(qt.QGraphicsTextItem.ItemIsSelectable, False)
        self.setFlag(qt.QGraphicsTextItem.ItemIsFocusable, True)

        self.setDefaultTextColor(qt.QColor(160, 160, 160, 255))
        self.limit = True
        self.setTabChangesFocus(False)
        self.setTextInteractionFlags(qt.QtCore.Qt.TextEditable)
        self._cache_value = None
        self._select_text = False
        self._just_mouse_pressed = True
        self._placeholder = False

    def boundingRect(self):

        if self.limit:
            return self.rect
        else:
            rect = super(GraphicTextItem, self).boundingRect()
            return rect

    def mousePressEvent(self, event):

        accepted = super(GraphicTextItem, self).mousePressEvent(event)

        if self._select_text:
            self.select_text()
            self._select_text = False

        if self._just_mouse_pressed:
            self._just_mouse_pressed = False

        if self._placeholder:
            self.cursor_start()

        return accepted

    def mouseMoveEvent(self, event):

        if self._placeholder:
            event.ignore()
        else:
            super(GraphicTextItem, self).mouseMoveEvent(event)

    def focusInEvent(self, event):
        if not self._allow_focus_in:
            self.clearFocus()
            event.setAccepted(True)
            return

        self.setTextInteractionFlags(qt.QtCore.Qt.TextEditorInteraction)
        super(GraphicTextItem, self).focusInEvent(event)
        self._cache_value = self.toPlainText()
        self.edit.emit(True)

        self.scene().editing_text = True

        event.setAccepted(True)

    def focusOutEvent(self, event):
        if not self._allow_focus_in:
            self.clearFocus()
            event.setAccepted(True)
            return

        accepted = super(GraphicTextItem, self).focusOutEvent(event)
        # test
        emit_change = True
        if self.toPlainText() == self._cache_value:
            emit_change = False

        if emit_change:
            self.send_change.emit()
        self._cache_value = self.toPlainText()
        self.edit.emit(False)
        self.setTextInteractionFlags(qt.QtCore.Qt.TextEditable)
        self._just_mouse_pressed = True
        self.scene().editing_text = False
        return accepted

    def event(self, event):
        if event.type() == qt.QtCore.QEvent.KeyPress:
            self._cache_value = None
            if event.key() == qt.QtCore.Qt.Key_Tab:
                self._emit_tab(self.tab_pressed)
                return True
            if event.key() == qt.QtCore.Qt.Key_Backtab:
                self._emit_tab(self.backtab_pressed)
                return True

        return super(GraphicTextItem, self).event(event)

    def _emit_tab(self, tab_signal):

        tab_signal.emit()
        self.clearFocus()

    def keyPressEvent(self, event):
        self.limit = False
        self.before_text_changed.emit()
        key = event.key()
        if key == qt.QtCore.Qt.Key_Return or key == qt.QtCore.Qt.Key_Enter:
            # self.send_change.emit()

            self.cursor_end()
            self.clearFocus()
            # self.edit.emit(False)

            return True
        else:
            result = super(GraphicTextItem, self).keyPressEvent(event)
            self.after_text_changed.emit()
            return result

    def paint(self, painter, option, widget):
        option.state = qt.QStyle.State_None
        super(GraphicTextItem, self).paint(painter, option, widget)

    def select_text(self):
        cursor = self.textCursor()
        cursor.select(qt.QTextCursor.Document)
        self.setTextCursor(cursor)

    def clear_selection(self):
        cursor = qt.QTextCursor(self.document())
        cursor.clearSelection()
        self.setTextCursor(cursor)

    def cursor_start(self):
        text_cursor = qt.QTextCursor(self.document())
        text_cursor.movePosition(qt.QTextCursor.Start)
        self.setTextCursor(text_cursor)

    def cursor_end(self):
        text_cursor = qt.QTextCursor(self.document())
        text_cursor.movePosition(qt.QTextCursor.End)
        self.setTextCursor(text_cursor)

    def cursor_reset(self):
        cursor = qt.QTextCursor()
        self.setTextCursor(cursor)

    def strip(self):
        text = self.toPlainText()
        text = text.strip()
        text.replace('\t', '')
        self.setPlainText(text)

    def set_allow_focus(self, bool_value):
        self._allow_focus_in = bool_value


class BlockHighlighter(SyntaxHighlighter):

    def __init__(self, document):
        super(BlockHighlighter, self).__init__(document)
        self.highlight_block_number = None
        self.format = qt.QTextCharFormat()
        self.format.setBackground(qt.QColor().fromRgbF(0.18, 0.18, 0.18))

    def highlightBlock(self, text):

        block_number = self.currentBlock().blockNumber()
        if block_number == self.highlight_block_number and type(self.highlight_block_number) == int:
            self.setFormat(0, len(text), self.format)

    def setHighlightBlock(self, block_number):
        self.highlight_block_number = block_number
        self.rehighlight()


class CompletionTextItem(GraphicTextItem):

    text_clicked = create_signal(object)

    def __init__(self, text=None, parent=None, rect=None):
        super(CompletionTextItem, self).__init__(text, parent, rect)
        self.setFlag(qt.QGraphicsTextItem.ItemIsFocusable, False)
        self.setFlag(qt.QGraphicsTextItem.ItemStopsClickFocusPropagation, True)
        self.setFlag(qt.QGraphicsTextItem.ItemStopsFocusHandling, True)
        self.highlighter = BlockHighlighter(self.document())

    def get_section(self, position):

        pos_y = position.y() - self.pos().y()

        font_metrics = qt.QFontMetrics(self.font())
        line_height = font_metrics.height()
        part = pos_y / line_height
        section = math.floor(part)
        return section

    def mousePressEvent(self, event):

        section = self.get_section(event.pos())

        block = self.document().findBlockByLineNumber(section)

        self.edit.emit(True)
        self.limit = False

        self.text_clicked.emit(block.text())
        self.hide()

        event.isAccepted()
        return True

    def hoverMoveEvent(self, event):

        section = self.get_section(event.pos())

        self.highlighter.setHighlightBlock(section)

        return super(CompletionTextItem, self).hoverMoveEvent(event)


class NumberTextItem(GraphicTextItem):

    # tab_pressed = qt.create_signal()

    def __init__(self, text=None, parent=None, rect=None):
        super(NumberTextItem, self).__init__(text, parent, rect)
        self.setDefaultTextColor(qt.QColor(0, 0, 0, 255))

    def keyPressEvent(self, event):
        self.before_text_changed.emit()

        accept_text = True
        result = True
        text = event.text()

        if event.key() == qt.QtCore.Qt.Key_Return or event.key() == qt.QtCore.Qt.Key_Enter:
            # self.send_change.emit()
            self.clearFocus()
            # self.edit.emit(False)

            accept_text = False

        if event.key() == qt.QtCore.Qt.Key_Tab:
            accept_text = False

        if accept_text and not self._is_text_acceptable(text):
            accept_text = False

        if accept_text:
            result = super(NumberTextItem, self).keyPressEvent(event)

        self.after_text_changed.emit()

        return result

    def mousePressEvent(self, event):
        just_pressed = self._just_mouse_pressed
        if just_pressed:
            self.select_text()
            if self._just_mouse_pressed:
                self._just_mouse_pressed = False
            return True
        else:
            return super(GraphicTextItem, self).mousePressEvent(event)

    def _is_text_acceptable(self, text):
        full_text = self.toPlainText()

        if text == '.' and full_text.find('.') > -1:
            selected_text = self.textCursor().selectedText()
            if selected_text.find('.') > -1:
                return True

            return False
        elif text.isalpha():
            return False
        else:
            return True


class StringItem(AttributeGraphicItem):
    item_type = ItemType.WIDGET
    edit = create_signal(object)
    changed = create_signal(object, object)

    def __init__(self, parent=None, width=80, height=17):
        self._using_placeholder = False
        self.nice_name = ''

        super(StringItem, self).__init__()

        self.setParentItem(parent)
        self.width = width
        self.height = height
        self._init_values()
        self._init_paint()
        self._build_items()

        self.setFlag(qt.QGraphicsItem.ItemIsFocusable)

        self._paint_base_text = True

    def _init_values(self):

        self.limit = True
        self._text_pixel_size = 12
        self._background_color = qt.QColor(30, 30, 30, 255)
        self._edit_mode = False
        self._completion_examples = []
        self._completion_examples_current = []
        self._completion_rect = None

        self.rect = qt.QtCore.QRect(10, 2, self.width, self.height)
        text_rect = qt.QtCore.QRect(0, self.rect.y(), self.width, self.height)
        self.text_rect = text_rect

        self.text_item = None

    def _build_items(self):
        self.place_holder = ''

        self.text_item = self._define_text_item()

        self.text_item.setTextWidth(self.width)
        self.text_item.edit.connect(self._edit)

        self.text_item.setPos(10, -2)
        self.text_item.setFont(self.font)
        self.text_item.setFlag(qt.QGraphicsItem.ItemIsFocusable)
        self.text_item.setFlag(qt.QGraphicsItem.ItemClipsToShape)

        self.text_item.setParentItem(self)
        self.text_item.before_text_changed.connect(self._before_text_changed)
        self.text_item.after_text_changed.connect(self._after_text_changed)
        self.text_item.send_change.connect(self._emit_change)

        self.completion_text_item = CompletionTextItem(rect=self.text_rect)
        self.completion_text_item.hide()
        self.completion_text_item.setParentItem(self)
        self.completion_text_item.setPos(15, 5)
        self.completion_text_item.text_clicked.connect(self._set_text_from_completion)

        self.dynamic_text_rect = self._get_dynamic_text_rect()

    def _define_text_item(self):
        return GraphicTextItem(rect=self.text_rect)

    def _define_text_color(self):
        return qt.QColor(160, 160, 160, 255)

    def boundingRect(self):
        return self.rect

    def _init_paint(self):
        self.font = qt.QFont()
        self.font.setPixelSize(self._text_pixel_size)

        # Brush.
        self.brush = qt.QBrush()
        self.brush.setStyle(qt.QtCore.Qt.SolidPattern)
        self.brush.setColor(self._background_color)

        # Pen.
        self.pen = qt.QPen()
        self.pen.setStyle(qt.QtCore.Qt.SolidLine)
        self.pen.setWidth(.5)
        self.pen.setColor(qt.QColor(90, 90, 90, 255))

        self.title_font = qt.QFont()
        self.title_font.setPixelSize(10)
        self.title_pen = qt.QPen()
        self.title_pen.setWidth(.5)
        self.title_pen.setColor(qt.QColor(200, 200, 200, 255))

    def paint(self, painter, option, widget):

        self.brush.setColor(self._background_color)
        self.font.setPixelSize(self._text_pixel_size)
        if not self._paint_base_text:
            return

        painter.setBrush(self.brush)
        painter.setFont(self.font)
        painter.setPen(self.pen)

        if not self.title_only:
            painter.drawRoundedRect(self.dynamic_text_rect, 0, 0)
        if self.title_only and self.title_show:
            painter.setPen(self.title_pen)
            painter.setFont(self.title_font)
            painter.drawText(15, 13, self.nice_name)

        if self._completion_examples_current and self._completion_rect:

            painter.drawRoundedRect(self._completion_rect, 0, 0)

    def _set_text_from_completion(self, text):
        self.text_item.setPlainText(text)
        self.placeholder_state(False)

        self._completion_examples_current = []
        self.completion_text_item.hide()

        if self._edit_mode:
            self.text_item.setFocus(qt.QtCore.Qt.MouseFocusReason)
            self.text_item.cursor_end()

        else:
            self.text_item.clearFocus()

    def _edit(self, bool_value):
        if self._edit_mode == bool_value:
            return

        self._edit_mode = bool_value
        self.edit.emit(bool_value)
        self.scene().clearSelection()

        if bool_value:
            self._edit_on()

        else:
            self._edit_off()

    def _edit_on(self):
        self._edit_mode = True
        self.limit = False

        self.text_item.limit = False
        self.completion_text_item.setFlag(qt.QGraphicsItem.ItemClipsToShape)

        if self.placeholder_state():
            self.text_item.cursor_start()
        #    self.text_item._select_text = True
        else:
            self.text_item.cursor_end()

        current_text = self.text_item.toPlainText()
        self._update_completion(current_text)
        self.dynamic_text_rect = self._get_dynamic_text_rect()

    def _edit_off(self):
        self._edit_mode = False
        self.limit = True
        self.text_item.limit = True

        if self._completion_examples_current:
            text = self._completion_examples_current[0]
            self.text_item.setPlainText(text)

        self._completion_examples_current = []
        self.completion_text_item.hide()

        self.dynamic_text_rect = self._get_dynamic_text_rect()
        self.text_item.clear_selection()

        self.text_item.clearFocus()
        self.text_item.cursor_reset()

    def _before_text_changed(self):

        current_text = self.text_item.toPlainText()
        if self.placeholder_state() and current_text:
            self.text_item.setPlainText('')
            self.placeholder_state(False)

    def _after_text_changed(self):
        self.dynamic_text_rect = self._get_dynamic_text_rect()
        current_text = self.text_item.toPlainText()
        if current_text:
            self._update_completion(current_text)
        else:
            self._load_matches('')
            if self.place_holder:
                self.text_item.setPlainText(self.place_holder)
                self.placeholder_state(True)

    def _update_completion(self, current_text):
        matches = self._get_completion_matches(current_text)
        if matches:
            self._load_matches(matches)

    def _get_completion_matches(self, text):
        if self._completion_examples:
            matches = []
            matches_start = []
            matches_any = []

            for example in self._completion_examples:
                found = False
                if example.find(text) > 0:
                    matches_any.append(example)
                    found = True
                if example.startswith(text):
                    matches_start.append(example)
                    found = True
                if not found:

                    if example.find(text.title()) > 0:
                        matches_any.append(example)
                    if example.startswith(text.title()):
                        matches_start.append(example)

            if matches_start:
                matches += matches_start
            if matches_any:
                matches += matches_any

            return matches

    def _load_matches(self, matches):

        if len(matches) > 9:
            matches = matches[:9]

        self._completion_examples_current = matches

        text = ''
        for example in self._completion_examples_current:
            text += '\n%s' % example
        self.completion_text_item.setPlainText(text)
        self.completion_text_item.setFlag(qt.QGraphicsItem.ItemClipsToShape)
        self.completion_text_item.show()

        self._completion_rect = self._get_completion_rect()

    def _get_completion_rect(self):
        size_value = self.completion_text_item.document().size()
        width = self.rect.width() * 1.3
        height = size_value.height()
        if height > 200:
            height = 200
        rect = qt.QtCore.QRect(0,
                               12,
                               width,
                               height)
        self.completion_text_item.rect = rect

        rect = qt.QtCore.QRect(10,
                   self.height + 7,
                   width,
                   height + 7)
        return rect

    def _get_dynamic_text_rect(self):
        size_value = self.text_item.document().size()

        if self.text_item.limit:
            rect = self.rect
        else:

            width = self.rect.width() * 1.3

            rect = qt.QtCore.QRect(10,
                                   0,
                                   width,
                                   size_value.height())
            if self.text_item:
                self.text_item.setTextWidth(width)

        return rect

    def _emit_change(self):

        if self.text_item:
            # test
            # if self.text_item.toPlainText() == self.text_item._cache_value:
                # return
            self.base.value = self.get_value()

        self.changed.emit(self.base.name, self.get_value())

    def set_background_color(self, qcolor):

        self._background_color = qcolor

    def set_text_pixel_size(self, pixel_size):
        self._text_pixel_size = pixel_size
        self.font.setPixelSize(self._text_pixel_size)

    def set_placeholder(self, text):
        self.place_holder = text
        self.placeholder_state(True)
        if self.text_item:
            self.text_item.setPlainText(self.place_holder)

    def placeholder_state(self, state=None):
        if state != None:
            self._using_placeholder = state

            if self.text_item:
                self.text_item._placeholder = self._using_placeholder

                if self._using_placeholder:
                    self.text_item.setDefaultTextColor(qt.QColor(80, 80, 80, 255))
                    self.text_item._placeholder = True
                else:
                    self.text_item.setDefaultTextColor(self._define_text_color())
                    self.text_item._placeholder = False

        return self._using_placeholder

    def set_completion_examples(self, list_of_strings):
        self._completion_examples = list_of_strings

    def get_value(self):
        if self.placeholder_state():
            return ['']
        value = self.text_item.toPlainText()
        return [value]

    def set_value(self, value):

        if isinstance(value, list) and len(value) == 1:
            value = value[0]

        if not value:
            self.placeholder_state(True)
            if self.place_holder:
                self.text_item.setPlainText(self.place_holder)
            return

        self.placeholder_state(False)

        self.text_item.setPlainText(str(value))

    def set_name(self, name):
        super(StringItem, self).set_name(name)
        self.set_placeholder(self.nice_name)

    def set_title_only(self, bool_value):
        super(StringItem, self).set_title_only(bool_value)

        if self.text_item:
            if bool_value:
                self.text_item.hide()
            else:
                self.text_item.show()

    def set_allow_focus(self, bool_value):
        if self.text_item:
            self.text_item.set_allow_focus(bool_value)


class BoolGraphicItem(AttributeGraphicItem):
    item_type = ItemType.WIDGET
    changed = create_signal(object, object)

    def __init__(self, parent=None, width=15, height=15):
        self.value = None
        self.title_only = False
        self.title_show = True
        super(AttributeGraphicItem, self).__init__(parent)
        self.setFlag(qt.QGraphicsItem.ItemIsSelectable, False)
        self.nice_name = ''

        self.rect = qt.QtCore.QRect(10, 0, width, height)

        self._init_paint()

    def _init_paint(self):
        # Brush.
        self.brush = qt.QBrush()
        self.brush.setStyle(qt.QtCore.Qt.SolidPattern)
        self.brush.setColor(qt.QColor(30, 30, 30, 255))

        # Pen.
        self.pen = qt.QPen()
        self.pen.setStyle(qt.QtCore.Qt.SolidLine)
        self.pen.setWidth(1)
        self.pen.setColor(qt.QColor(120, 120, 120, 255))

        self.pen_select = qt.QPen()
        self.pen_select.setStyle(qt.QtCore.Qt.SolidLine)
        self.pen_select.setWidth(3)
        self.pen_select.setColor(qt.QColor(255, 255, 255, 255))

        self.title_font = qt.QFont()
        self.title_font.setPixelSize(10)
        self.title_pen = qt.QPen()
        self.title_pen.setWidth(.5)
        self.title_pen.setColor(qt.QColor(200, 200, 200, 255))

        self.check_pen = qt.QPen()
        self.check_pen.setWidth(2)
        self.check_pen.setCapStyle(qt.QtCore.Qt.RoundCap)
        self.check_pen.setColor(qt.QColor(200, 200, 200, 255))

    def paint(self, painter, option, widget):
        if not self.title_only:
            painter.setBrush(self.brush)
            painter.setPen(self.pen)
            painter.drawRoundedRect(self.rect, 5, 5)

            if self.value:
                painter.setPen(self.check_pen)
                line1 = qt.QtCore.QLine(self.rect.x() + 3,
                                self.rect.y() + 7,
                                self.rect.x() + 6,
                                self.rect.y() + 12)

                line2 = qt.QtCore.QLine(self.rect.x() + 6,
                                self.rect.y() + 12,
                                self.rect.x() + 12,
                                self.rect.y() + 4)

                painter.drawLines([line1, line2])

        if self.title_show:
            painter.setPen(self.title_pen)
            painter.setFont(self.title_font)
            width = 30
            if self.title_only:
                width = 15

            painter.drawText(width, 12, self.nice_name)
        # painter.drawRect(self.rect)

    def mousePressEvent(self, event):

        # super(BoolGraphicItem, self).mousePressEvent(event)

        if self.value == 1:
            self.value = 0
        else:
            self.value = 1

        self.update()
        self.changed.emit(self.name, self.value)

        return True

    def boundingRect(self):
        return qt.QtCore.QRectF(self.rect)

    def get_value(self):
        value = super(BoolGraphicItem, self).get_value()
        return value

    def set_value(self, value):
        super(BoolGraphicItem, self).set_value(value)

    def set_name(self, name):
        super(BoolGraphicItem, self).set_name(name)
        self.nice_name = self._convert_to_nicename(name)


class IntGraphicItem(StringItem):

    def __init__(self, parent=None, width=50, height=15):
        super(IntGraphicItem, self).__init__(parent, width, height)

        self._using_placeholder = False
        self._nice_name = None
        self._background_color = qt.QColor(255 * .6 * .8, 255 * 1 * .8, 255 * .8 * .8, 255)

    def _define_text_item(self):
        return NumberTextItem(rect=self.text_rect)

    def _define_text_color(self):
        return qt.QColor(20, 20, 20, 255)

    def _init_paint(self):

        self.font = qt.QFont()
        self.font.setPixelSize(self._text_pixel_size)
        self.font.setBold(False)

        # Brush.
        self.brush = qt.QBrush()
        self.brush.setStyle(qt.QtCore.Qt.SolidPattern)
        self.brush.setColor(self._background_color)

        # Pen.
        self.pen = qt.QPen()
        self.pen.setStyle(qt.QtCore.Qt.SolidLine)
        self.pen.setWidth(.5)
        self.pen.setColor(qt.QColor(90, 90, 90, 255))

        self.title_font = qt.QFont()
        self.title_font.setPixelSize(10)
        self.title_pen = qt.QPen()
        self.title_pen.setWidth(.5)
        self.title_pen.setColor(qt.QColor(200, 200, 200, 255))

    def paint(self, painter, option, widget):

        option.state = qt.QStyle.State_None
        if self._nice_name:
            painter.setPen(self.title_pen)
            painter.setFont(self.title_font)
            width = self.width + 15
            height = 15

            if self.title_show:
                if self.title_only:
                    width = 15
                    height = 13
                painter.drawText(width, height, self._nice_name)

        if not self.title_only:
            super(IntGraphicItem, self).paint(painter, option, widget)

    def _edit(self, bool_value):
        if self._edit_mode == bool_value:
            return

        self._edit_mode = bool_value

        self.edit.emit(bool_value)
        self.scene().clearSelection()
        if bool_value:
            self.limit = False
            self.text_item.limit = False
            self.text_item.select_text()
            self.dynamic_text_rect = self._get_dynamic_text_rect()
        else:
            self.limit = True
            self.text_item.limit = True
            self.text_item.clear_selection()
            self.text_item.clearFocus()
            self.dynamic_text_rect = self._get_dynamic_text_rect()
            # self._emit_change()

    def _number_to_text(self, number):
        return str(int(number))

    def _text_to_number(self, text):
        number = 0
        if text:
            number = int(round(float(text), 0))

        return number

    def _current_text_to_number(self):

        if not self.text_item:
            return
        text = self.text_item.toPlainText()
        if text:
            number = self._text_to_number(text)
        else:
            number = 0

        return number

    def _emit_change(self):

        if self.text_item:
            # test
            # if self.text_item.toPlainText() == self.text_item._cache_value:
            #    return
            number = self._current_text_to_number()
            self.text_item.setPlainText(str(number))

        super(IntGraphicItem, self)._emit_change()

    def _before_text_changed(self):
        return

    def _after_text_changed(self):
        return

    def get_value(self):
        value = self._current_text_to_number()
        return [value]

    def set_value(self, value):
        if value:
            value = value[0]

        if self.text_item:
            self.text_item.setPlainText(self._number_to_text(value))

    def set_name(self, name):
        super(IntGraphicItem, self).set_name(name)
        self._nice_name = self._convert_to_nicename(name)


class NumberGraphicItem(IntGraphicItem):

    def _text_to_number(self, text):
        number = 0.00
        if text:
            number = round(float(text), 3)

        return number

    def _number_to_text(self, number):
        return str(round(number, 3))

    def set_value(self, value):
        super(StringItem, self).set_value(value)
        if isinstance(value, float):
            value = [value]

        value = value[0]
        if self.text_item:
            self.text_item.setPlainText(self._number_to_text(value))


class VectorGraphicItem(NumberGraphicItem):

    def __init__(self, parent=None, width=100, height=14):
        super(VectorGraphicItem, self).__init__(parent, width, height)
        self._paint_base_text = False
        self._edit_mode = False

    def _build_items(self):
        text_size = 8
        self.vector_x = AttributeItem()
        self.vector_x.set_graphic(NumberGraphicItem(self, 35))
        self.vector_x.graphic.setZValue(100)
        self.vector_x.graphic.set_background_color(qt.QColor(255 * .8, 200 * .8, 200 * .8, 255))

        self.vector_y = AttributeItem()
        self.vector_y.set_graphic(NumberGraphicItem(self, 35))
        self.vector_y.graphic.moveBy(35, 0)
        self.vector_y.graphic.setZValue(90)
        self.vector_y.graphic.set_background_color(qt.QColor(200 * .8, 255 * .8, 200 * .8, 255))

        self.vector_z = AttributeItem()
        self.vector_z.set_graphic(NumberGraphicItem(self, 35))
        self.vector_z.graphic.moveBy(70, 0)
        self.vector_z.graphic.setZValue(80)
        self.vector_z.graphic.set_background_color(qt.QColor(200 * .8, 200 * .8, 255 * .8, 255))

        self.vector_x.graphic.changed.connect(self._emit_vector_change)
        self.vector_y.graphic.changed.connect(self._emit_vector_change)
        self.vector_z.graphic.changed.connect(self._emit_vector_change)

        self.vector_x.graphic.edit.connect(self._update_edit_state)
        self.vector_y.graphic.edit.connect(self._update_edit_state)
        self.vector_z.graphic.edit.connect(self._update_edit_state)

        self.numbers = [self.vector_x, self.vector_y, self.vector_z]

        for vector in self.numbers:
            vector.graphic.set_text_pixel_size(text_size)

        self.vector_x.graphic.text_item.tab_pressed.connect(self._handle_tab_x)
        self.vector_y.graphic.text_item.tab_pressed.connect(self._handle_tab_y)
        self.vector_z.graphic.text_item.tab_pressed.connect(self._handle_tab_z)
        self.vector_x.graphic.text_item.backtab_pressed.connect(self._handle_backtab_x)
        self.vector_y.graphic.text_item.backtab_pressed.connect(self._handle_backtab_y)
        self.vector_z.graphic.text_item.backtab_pressed.connect(self._handle_backtab_z)

    def _set_other_focus(self, other_item):
        graphic = other_item.graphic

        graphic.text_item.setTextInteractionFlags(qt.QtCore.Qt.TextEditorInteraction)
        graphic.text_item.setFocus(qt.QtCore.Qt.TabFocusReason)
        self.edit_mode = True

    def _update_edit_state(self, edit_state):
        self._edit_mode = edit_state

    def _handle_tab_x(self):
        self._set_other_focus(self.vector_y)

    def _handle_tab_y(self):
        self._set_other_focus(self.vector_z)

    def _handle_tab_z(self):
        self._set_other_focus(self.vector_x)

    def _handle_backtab_x(self):
        self._set_other_focus(self.vector_z)

    def _handle_backtab_y(self):
        self._set_other_focus(self.vector_x)

    def _handle_backtab_z(self):
        self._set_other_focus(self.vector_y)

    def _emit_vector_change(self):
        self._emit_change()

    def _emit_change(self):
        self.changed.emit(self.base.name, self.get_value())
        self._edit_mode = False

    def _init_paint(self):
        super(VectorGraphicItem, self)._init_paint()
        self.title_font = qt.QFont()
        self.title_font.setPixelSize(8)

    def get_value(self):

        value_x = self.numbers[0].value[0]
        value_y = self.numbers[1].value[0]
        value_z = self.numbers[2].value[0]

        return [(value_x, value_y, value_z)]

    def set_value(self, value):
        if not value:
            return
        self.numbers[0].value = [value[0][0]]
        self.numbers[1].value = [value[0][1]]
        self.numbers[2].value = [value[0][2]]

    def set_title_only(self, bool_value):
        super(VectorGraphicItem, self).set_title_only(bool_value)
        if bool_value:
            self.title_font.setPixelSize(10)
            self.vector_x.graphic.hide()
            self.vector_y.graphic.hide()
            self.vector_z.graphic.hide()
        else:
            self.vector_x.graphic.show()
            self.vector_y.graphic.show()
            self.vector_z.graphic.show()
            self.title_font.setPixelSize(8)

    def set_allow_focus(self, bool_value):

        self.vector_x.graphic.set_allow_focus(bool_value)
        self.vector_y.graphic.set_allow_focus(bool_value)
        self.vector_z.graphic.set_allow_focus(bool_value)


class ColorPickerItem(AttributeGraphicItem):
    item_type = ItemType.WIDGET
    changed = create_signal(object, object)

    def __init__(self, parent=None, width=40, height=14):
        super(ColorPickerItem, self).__init__(parent)
        self._name = 'color'

        self.rect = qt.QtCore.QRect(10, 15, width, height)

        self._init_paint()

    def _init_paint(self):
        # Brush.
        self.brush = qt.QBrush()
        self.brush.setStyle(qt.QtCore.Qt.SolidPattern)
        self.brush.setColor(qt.QColor(255, 255, 0, 255))

        # Pen.
        self.pen = qt.QPen()
        self.pen.setStyle(qt.QtCore.Qt.SolidLine)
        self.pen.setWidth(1)
        self.pen.setColor(qt.QColor(20, 20, 20, 255))

        self.pen_select = qt.QPen()
        self.pen_select.setStyle(qt.QtCore.Qt.SolidLine)
        self.pen_select.setWidth(3)
        self.pen_select.setColor(qt.QColor(255, 255, 255, 255))

        self.title_font = qt.QFont()
        self.title_font.setPixelSize(10)
        self.title_pen = qt.QPen()
        self.title_pen.setWidth(.5)
        self.title_pen.setColor(qt.QColor(200, 200, 200, 255))

    def paint(self, painter, option, widget):
        if not self.title_only:
            painter.setBrush(self.brush)
            if self.isSelected():
                painter.setPen(self.pen_select)
            else:
                painter.setPen(self.pen)

            painter.drawRoundedRect(self.rect, 5, 5)

        width = 55
        if self.title_show:
            if self.title_only:
                width = 15

            painter.setPen(self.title_pen)
            painter.setFont(self.title_font)

            painter.drawText(qt.QtCore.QPoint(width, 26), self.nice_name)

    def mousePressEvent(self, event):

        # super(ColorPickerItem, self).mousePressEvent(event)

        color_dialog = qt.QColorDialog(self.scene().activeWindow())
        color_dialog.setWindowFlags(color_dialog.windowFlags() | qt.QtCore.Qt.WindowStaysOnTopHint)
        # color = color_dialog.getColor()
        color_dialog.activateWindow()
        color_dialog.setFocus()

        initial_value = self.get_value()[0]
        initial_color = qt.QColor()
        initial_color.setRgbF(initial_value[0], initial_value[1], initial_value[2], 1.0)
        color_dialog.setCurrentColor(initial_color)

        color_dialog.exec_()

        color = color_dialog.currentColor()

        if not color.isValid():
            return True

        self.brush.setColor(color)
        self.update()

        self.changed.emit(self.name, self.get_value())

        return True

    def boundingRect(self):
        return qt.QtCore.QRectF(self.rect)

    def get_value(self):
        color = self.brush.color()
        color_value = color.getRgbF()
        color_value = [color_value[0], color_value[1], color_value[2], 1.0]
        return [color_value]

    def set_value(self, value):
        if not value:
            return
        if isinstance(value, list) and len(value) == 1:
            value = value[0]
        color = qt.QColor()
        color.setRgbF(value[0], value[1], value[2], 1.0)
        self.brush.setColor(color)


class TitleItem(AttributeGraphicItem):

    item_type = ItemType.WIDGET

    def __init__(self, parent=None):
        super(TitleItem, self).__init__(parent)

        self.rect = qt.QtCore.QRect(0, 0, 150, 20)
        # self.rect = qt.QtCore.QRect(10,10,50,20)

        self.font = qt.QFont()
        self.font.setPixelSize(10)
        self.font.setBold(True)

        self.font_metrics = qt.QFontMetrics(self.font)

        # Brush.
        self.brush = qt.QBrush()
        self.brush.setStyle(qt.QtCore.Qt.SolidPattern)
        self.brush.setColor(qt.QColor(60, 60, 60, 255))

        # Pen.
        self.pen = qt.QPen()
        self.pen.setStyle(qt.QtCore.Qt.SolidLine)
        self.pen.setWidth(.5)
        self.pen.setColor(qt.QColor(200, 200, 200, 255))

    def paint(self, painter, option, widget):
        painter.setBrush(self.brush)
        painter.setFont(self.font)
        painter.setPen(self.pen)

        bounding_rect = self.font_metrics.boundingRect(self.name)

        painter.drawText(6, 13, self.name)

        parent_item = self.parentItem()
        rect = parent_item.boundingRect()
        painter.drawLine(bounding_rect.width() + 15, 10, rect.width() - 20, 10)

    def boundingRect(self):
        return qt.QtCore.QRectF(self.rect)

#--- Sockets


class NodeSocketItem(AttributeGraphicItem):

    def __init__(self, base=None):
        super(NodeSocketItem, self).__init__()
        self.base = base
        self.new_line = None
        self.color = None
        self.rect = None
        self.side_socket_height = None
        self.pen = None
        self.brush = None
        self.node_width = None
        self.draw_name = True

        self.init_socket(self.base.socket_type, self.base.data_type)

        self.font = qt.QFont()
        self.font.setPixelSize(10)

        self.get_nice_name()

    def set_draw_name(self, bool_value):
        self.draw_name = bool_value

    def get_nice_name(self):

        name = self.base._name

        if name:
            split_name = name.split('_')
            if split_name:
                found = []
                for name in split_name:
                    name = name.title()
                    found.append(name)
                self.nice_name = ' '.join(found)
            else:
                self.nice_name = name.title()
        else:
            self.nice_name = None

    def init_socket(self, socket_type, data_type):
        self.node_width = 150
        self.rect = qt.QtCore.QRectF(0.0, 0.0, 0.0, 0.0)

        self.side_socket_height = 0

        # Brush.
        self.brush = qt.QBrush()
        self.brush.setStyle(qt.QtCore.Qt.SolidPattern)

        self.color = qt.QColor(30, 30, 30, 255)

        self.brush.setColor(self.color)

        # Pen.
        self.pen = qt.QPen()

        self.pen.setColor(qt.QColor(200, 200, 200, 255))

        if data_type == rigs.AttrType.TRANSFORM:
            self.color = qt.QColor(100, 200, 100, 255)
        if data_type == rigs.AttrType.STRING:
            self.color = qt.QColor(100, 150, 220, 255)
        if data_type == rigs.AttrType.COLOR:
            self.color = qt.QColor(220, 150, 100, 255)
        if data_type == rigs.AttrType.BOOL:
            self.color = qt.QColor(230, 90, 100, 255)
        if data_type == rigs.AttrType.INT:
            self.color = qt.QColor(170, 90, 180, 255)
        if data_type == rigs.AttrType.NUMBER:
            self.color = qt.QColor(190, 120, 190, 255)
        if data_type == rigs.AttrType.VECTOR:
            self.color = qt.QColor(170, 70, 160, 255)
        self.brush.setColor(self.color)

        if socket_type == SocketType.IN:
            self.rect = qt.QtCore.QRect(-10.0, self.side_socket_height, 20.0, 20.0)

        if socket_type == SocketType.OUT:
            self.rect = qt.QtCore.QRect(self.node_width + 23, 5, 20.0, 20.0)

        if socket_type == SocketType.TOP:
            self.rect = qt.QtCore.QRect(10.0, -10.0, 15.0, 15.0)

    def boundingRect(self):
        return qt.QtCore.QRectF(self.rect)

    def paint(self, painter, option, widget):
        painter.setBrush(self.brush)
        painter.setPen(self.pen)
        self.pen.setStyle(qt.QtCore.Qt.NoPen)
        self.pen.setWidth(0)
        painter.setPen(self.pen)

        painter.setFont(self.font)

        if self.base.socket_type == SocketType.IN:

            rect = qt.QtCore.QRectF(self.rect)
            rect.adjust(3.0, 3.0, -3.0, -3.0)
            painter.drawEllipse(rect)

            self.pen.setStyle(qt.QtCore.Qt.SolidLine)
            self.pen.setWidth(1)
            painter.setPen(self.pen)

            if self.base._data_type == rigs.AttrType.STRING:
                pass
            elif self.base._data_type == rigs.AttrType.VECTOR:
                pass
            elif self.base._data_type == rigs.AttrType.BOOL:
                pass
            elif self.base._data_type == rigs.AttrType.INT:
                pass
            elif self.base._data_type == rigs.AttrType.NUMBER:
                pass
            elif self.base._data_type == rigs.AttrType.COLOR:
                pass  #    painter.drawText(qt.QtCore.QPoint(55, self.side_socket_height + 14), self.nice_name)
            else:
                if self.draw_name:
                    painter.drawText(qt.QtCore.QPoint(15, self.side_socket_height + 14), self.nice_name)

        if self.base.socket_type == SocketType.OUT:

            parent = self.get_parent()
            if parent:
                self.node_width = parent.graphic.node_width

            self.rect.setX(self.node_width)

            poly = qt.QPolygon()

            poly.append(qt.QtCore.QPoint(0, 3))
            poly.append(qt.QtCore.QPoint(0, 17))
            poly.append(qt.QtCore.QPoint(6, 17))

            poly.append(qt.QtCore.QPoint(14, 12))
            poly.append(qt.QtCore.QPoint(15, 10))
            poly.append(qt.QtCore.QPoint(14, 8))

            poly.append(qt.QtCore.QPoint(6, 3))

            poly.translate(self.rect.x(), self.rect.y())
            painter.drawPolygon(poly)

            self.pen.setStyle(qt.QtCore.Qt.SolidLine)
            self.pen.setWidth(1)
            painter.setPen(self.pen)
            if qt.is_pyside6():
                name_len = painter.fontMetrics().horizontalAdvance(self.nice_name)
            else:
                name_len = painter.fontMetrics().width(self.nice_name)

            offset = self.node_width - 10 - name_len

            if self.draw_name:
                painter.drawText(qt.QtCore.QPoint(offset, self.side_socket_height + 17), self.nice_name)

        if self.base.socket_type == SocketType.TOP:
            rect = qt.QtCore.QRectF(self.rect)
            painter.drawRect(rect)

            self.pen.setStyle(qt.QtCore.Qt.SolidLine)
            self.pen.setWidth(1)
            painter.setPen(self.pen)

    def mousePressEvent(self, event):

        self.new_line = None

        if self.base.socket_type == SocketType.OUT:
            point_a = self.get_center()

            point_b = self.mapToScene(event.pos())
            self.new_line = NodeLine(point_a, point_b)

        elif self.base.socket_type == SocketType.IN:

            point_a = self.mapToScene(event.pos())
            point_b = self.get_center()

            self.new_line = NodeLine(point_a, point_b)

        else:
            super(NodeSocketItem, self).mousePressEvent(event)

        if self.new_line:
            self.base.add_line(self.new_line)

            self.scene().view.add_item(self.new_line)
            self.new_line.graphic.color = self.color

        self.new_line.graphic._follow_mouse = True

        return True

    def mouseMoveEvent(self, event):
        if not self.new_line:
            super(NodeSocketItem, self).mouseMoveEvent(event)
            return True

        if self.base.socket_type == SocketType.OUT:
            point_b = self.mapToScene(event.pos())
            self.new_line.graphic.point_b = point_b
        elif self.base.socket_type == SocketType.IN:
            point_a = self.mapToScene(event.pos())
            self.new_line.graphic.point_a = point_a
        else:
            super(NodeSocketItem, self).mouseMoveEvent(event)

        return True

    def mouseReleaseEvent(self, event):
        if not self.new_line:
            super(NodeSocketItem, self).mouseReleaseEvent(event)
            return True

        self.new_line.graphic.hide()

        graphic = self.scene().itemAt(event.scenePos().toPoint(), qt.QTransform())

        if not graphic or not hasattr(graphic, 'base'):
            self.new_line.graphic._follow_line = False
            self.base.remove_line(self.new_line)
            self.new_line = None
            return True

        item = graphic.base
        self.new_line.graphic.show()
        self.new_line.graphic._follow_mouse = False

        self.new_line = test_pass_connection(self.new_line, self.base, item)

        if self.new_line:
            self.connect_line(item, self.new_line)
            self.new_line = None
        else:
            super(NodeSocketItem, self).mouseReleaseEvent(event)

        return True

    def remove_existing(self, new_line):
        target_socket = new_line.target
        source_socket = new_line.source

        if target_socket and target_socket.lines:

            old_line = target_socket.lines[0]
            if old_line != new_line:
                old_line.source.remove_line(old_line)
                disconnect_socket(source_socket, target_socket, run_target=False)

    def connect_line(self, socket, new_line):
        if not socket.item_type == ItemType.SOCKET:
            return
        self.remove_existing(new_line)

        socket.add_line(new_line)
        self.scene().view.node_connect(new_line)

    def get_center(self):
        rect = self.boundingRect()
        center = None
        if self.base.socket_type == SocketType.OUT:
            center = qt.QtCore.QPointF(self.node_width + 14, rect.y() + rect.height() / 2.0)
        if self.base.socket_type == SocketType.IN:
            center = qt.QtCore.QPointF(rect.x() + rect.width() / 2.0, rect.y() + rect.height() / 2.0)
        if self.base.socket_type == SocketType.TOP:
            center = qt.QtCore.QPointF(rect.x() + rect.width() / 2.0, rect.y() + rect.height() / 2.0)

        center = self.mapToScene(center)

        return center

    def get_parent(self):
        return self.base.parent

    def update_lines(self):

        for line in self.base.lines:
            if line.graphic:
                point_a = None
                point_b = None

                if line.target.graphic == self:
                    point_b = self.get_center()
                if line.source.graphic == self:
                    point_a = self.get_center()

                line.graphic.update_path(point_a=point_a, point_b=point_b)


class NodeSocket(AttributeItem):
    item_type = ItemType.SOCKET

    def __init__(self, socket_type=SocketType.IN, name=None, value=None, data_type=None):
        self.socket_type = socket_type
        self.dirty = True
        self.parent = None
        self.lines = []

        super(NodeSocket, self).__init__()

        self._name = name
        self._value = value
        self._data_type = data_type

        self.graphic = None
        if not qt.is_batch():
            self.graphic = NodeSocketItem(self)

    def update_line_count(self, line_item):
        if self.socket_type == SocketType.IN or self.socket_type == SocketType.TOP:
            return
        line_count = len(self.lines)
        line_item.number = line_count

    def check_draw_number(self):

        if self.socket_type == SocketType.IN or self.socket_type == SocketType.TOP:
            return

        if not self.graphic:
            return
        line_count = len(self.lines)

        draw = False

        if line_count > 1:
            draw = True

        for line in self.lines:
            line.graphic.draw_number = draw

    def add_line(self, line_item):

        self.lines.append(line_item)

        self.update_line_count(line_item)
        self.check_draw_number()

    def remove_from_line(self, line_item):
        if line_item in self.lines:
            if line_item.source == self:
                line_item.source.lines.remove(line_item)
            if line_item.target == self:
                line_item.target.lines.remove(line_item)

            if line_item in self.lines:
                self.lines.remove(line_item)

        self.check_draw_number()

    def remove_line(self, line_item):
        removed = False

        if line_item in self.lines:

            if line_item.source:
                if line_item in line_item.source.lines:
                    line_item.source.lines.remove(line_item)
            if line_item.target:
                if line_item in line_item.target.lines:
                    line_item.target.lines.remove(line_item)

            if line_item in self.lines:
                self.lines.remove(line_item)

            removed = True

        if removed:
            scene = self.graphic.scene()

            scene.view.delete([line_item])

            inc = 1
            for line_item in self.lines:
                line_item.number = inc
                inc += 1

        self.check_draw_number()

    def remove_lines(self):

        for line_item in self.lines:
            self.remove_line(line_item)


class GraphicLine(GraphicsPathItem):

    def __init__(self, base, point_a=None, point_b=None):
        self.base = base
        super(GraphicLine, self).__init__()

        self.color = None
        self.number = 0
        self.draw_number = False
        self._point_a = point_a
        self._point_b = point_b
        self._follow_mouse = False
        self.setZValue(0)

        self.brush = qt.QBrush()
        self.brush.setStyle(qt.QtCore.Qt.SolidPattern)
        self.brush.setColor(qt.QColor(200, 200, 200, 255))

        self.pen = qt.QPen()
        self.pen.setStyle(qt.QtCore.Qt.SolidLine)
        self.pen.setWidth(2)
        self.pen.setColor(qt.QColor(200, 200, 200, 255))
        self.setPen(self.pen)

    def mousePressEvent(self, event):
        point = event.pos() - self.point_b

        if (point.manhattanLength() < 70):
            self.point_b = event.pos()
            self._follow_mouse = True
        return True

    def mouseMoveEvent(self, event):
        if self._follow_mouse:
            self.point_b = event.pos()

        return True

    def mouseReleaseEvent(self, event):
        if self._follow_mouse:
            self._follow_mouse = False
            items = self.scene().items(event.scenePos().toPoint())

            for item in items:
                item = item.base
                if hasattr(item, 'item_type'):
                    if item.item_type == ItemType.SOCKET:
                        self.point_b = item.graphic.get_center()
                        line = None

                        if self.base._target and hasattr(self.base._target.graphic, 'scene'):
                            self.base._target.graphic.scene().view.node_disconnect(self.base.source, self.base.target)

                        if hasattr(item.graphic, 'scene'):
                            if item.lines:
                                line = item.lines[0]
                                item.remove_line(line)
                                item.graphic.scene().view.node_disconnect(line.source, line.target)

                        if self.base.source:
                            line = test_pass_connection(self.base, self.base.source, item)

                        if line and hasattr(self.base._target.graphic, 'scene'):
                            self.base.target.add_line(line)
                            self.base._target.graphic.scene().view.node_connect(self.base)

                            return True

            if self.base._target:
                if hasattr(self.base._target, 'graphic'):
                    if hasattr(self.base._target.graphic, 'scene'):
                        if self.base.target.lines:
                            line = self.base.target.lines[0]

                            self.base.source.remove_line(line)
                            self.base._target.graphic.scene().view.node_disconnect(self.base.source, self.base.target)

            if self.base._source:
                self.base._source.remove_line(self)
        return True

    def shape(self):
        stroker = qt.QPainterPathStroker()
        stroker.setWidth(6)
        return stroker.createStroke(self.path())

    def update_path(self, point_a=None, point_b=None):

        if point_a:
            self.point_a = point_a
        if point_b:
            self.point_b = point_b

        path = qt.QPainterPath()
        path.moveTo(self.point_a)

        distance = util_math.get_distance_2D([self.point_a.x(), self.point_a.y()], [self.point_b.x(), self.point_b.y()])
        if distance == 0:
            distance = .1

        offset_out = .3
        offset_in = .4

        max_distance = 500
        fade = 1
        if distance > max_distance:
            fade = max(0.5, 1 - (util_math.fade_smoothstep(1 - (max_distance / distance))))

        spacing_out = distance * offset_out * fade
        spacing_in = distance * offset_in * fade

        ctrl1 = qt.QtCore.QPointF(self.point_a.x() + spacing_out, self.point_a.y())
        ctrl2 = qt.QtCore.QPointF(self.point_b.x() + -spacing_in, self.point_b.y())

        path.cubicTo(ctrl1, ctrl2, self.point_b)

        self.setPath(path)

    def paint(self, painter, option, widget):

        if hasattr(self, 'color') and self.color:
            lighter = False
            if self.color == qt.QColor(60, 60, 60, 255):
                lighter = True

            if lighter:
                color = self.color.darker(70)
            else:
                color = self.color.lighter(70)
            self.brush.setColor(color)
            self.pen.setColor(color)

        path = self.path()

        zoom = self.scene().zoom
        if zoom < .4 and zoom >= .2:
            self.pen.setWidth(10)
        elif zoom < .2:
            self.pen.setWidth(20)
        else:
            self.pen.setWidth(2)
        painter.setPen(self.pen)

        painter.drawPath(path)

        painter.setBrush(self.brush)
        if self.point_a and self.point_b:
            painter.drawEllipse(self.point_b.x() - 3.0,
                                self.point_b.y() - 3.0,
                                6.0,
                                6.0)

        # draw arrow

        if path.length() < 50:
            return

        point = path.pointAtPercent(0.5)
        point_test = path.pointAtPercent(0.51)

        point_orig = qt.QtCore.QPointF(point.x() + 1.0, point.y())

        point_orig = point_orig - point
        point_test = point_test - point

        dot = point_orig.x() * point_test.x() + point_orig.y() * point_test.y()
        det = point_orig.x() * point_test.y() - point_orig.y() * point_test.x()
        angle = math.atan2(det, dot)

        poly = qt.QPolygonF()
        poly.append(qt.QtCore.QPointF(math.cos(angle) * 0 - math.sin(angle) * -5,
                                      math.sin(angle) * 0 + math.cos(angle) * -5))
        poly.append(qt.QtCore.QPointF(math.cos(angle) * 10 - math.sin(angle) * 0,
                                      math.sin(angle) * 10 + math.cos(angle) * 0))

        poly.append(qt.QtCore.QPointF(math.cos(angle) * 0 - math.sin(angle) * 5,
                                      math.sin(angle) * 0 + math.cos(angle) * 5))

        poly.translate(point.x(), point.y())

        painter.drawPolygon(poly)

        if self.draw_number:

            text_point = path.pointAtPercent(.75)

            if hasattr(self, 'color') and self.color:
                color = self.color.lighter(60)
                self.pen.setColor(color)
            painter.setPen(self.pen)
            painter.drawText(text_point.x(), (text_point.y() - 5), str(self.number))

    @property
    def point_a(self):
        return self._point_a

    @point_a.setter
    def point_a(self, point):
        self._point_a = point
        self.update_path()

    @property
    def point_b(self):
        return self._point_b

    @point_b.setter
    def point_b(self, point):
        self._point_b = point
        self.update_path()


class NodeLine(object):
    item_type = ItemType.LINE

    def __init__(self, point_a=None, point_b=None):
        self.graphic = None
        self._source = None
        self._target = None
        self._number = 0

        if not qt.is_batch():
            self.graphic = GraphicLine(self, point_a, point_b)

    @property
    def source(self):
        return self._source

    @source.setter
    def source(self, widget):
        self._source = widget

    @property
    def target(self):
        return self._target

    @target.setter
    def target(self, widget):
        self._target = widget

    @property
    def number(self):
        return self._number

    @number.setter
    def number(self, value):
        if self.graphic:
            self.graphic.number = value
        self._number = value

    def store(self):
        item_dict = OrderedDict()

        source = self._source
        target = self._target

        item_dict['type'] = self.item_type

        if source:
            item_dict['source'] = source.get_parent().uuid
            item_dict['source name'] = source.name
        if target:
            item_dict['target'] = target.get_parent().uuid
            item_dict['target name'] = target.name

        return item_dict

    def load(self, item_dict):
        if 'source' not in item_dict:
            return

        source_uuid = item_dict['source']
        target_uuid = item_dict['target']

        source_name = item_dict['source name']
        target_name = item_dict['target name']

        if source_uuid in uuids and target_uuid in uuids:

            source_item = uuids[source_uuid]
            target_item = uuids[target_uuid]

            source_socket = source_item.get_socket(source_name)
            target_socket = target_item.get_socket(target_name)

            if not source_socket:
                return

            if not target_socket:
                return

            self._source = source_socket
            self._target = target_socket

            source_socket.lines.append(self)
            target_socket.lines.append(self)

            line_count = len(source_socket.lines)
            self.number = line_count

            if self.graphic:

                target_node = target_socket.parent
                widget = target_node.get_widget(target_socket.name)
                if widget:
                    widget.set_title_only(True)

                center_a = source_socket.graphic.get_center()
                center_b = target_socket.graphic.get_center()

                self.graphic._point_a = center_a
                self.graphic._point_b = center_b

                self.graphic.color = source_socket.graphic.color
                source_socket.check_draw_number()

                self.graphic.update_path()

    def delete(self):
        scene = self.graphic.scene()
        if scene:
            self.graphic.scene().removeItem(self.graphic)

#--- Nodes


__nodes__ = {}


class GraphicsItem(LibGraphicsItem):

    def __init__(self, parent=None, base=None):
        self.base = base
        self.node_width = self._init_node_width()
        self._left_over_space = None
        self._current_socket_pos = None
        self.brush = None
        self.pen_run = None
        self.pen_select = None
        self.pen = None
        self.rect = None
        self._running = False

        super(GraphicsItem, self).__init__(parent)

        self.brush_color = qt.QColor(*self.base._init_color())
        self._auto_color = [self.brush_color.redF(), self.brush_color.greenF(), self.brush_color.blueF(), 1.0]

        self._z_value = 2000

        self.draw_node()

        self.setFlag(qt.QGraphicsItem.ItemIsFocusable)

        self.timer = qt.QtCore.QTimer()

        self.timer.timeout.connect(self._update_running)

    def _init_node_width(self):
        return 150

    def mouseMoveEvent(self, event):
        super(GraphicsItem, self).mouseMoveEvent(event)

        if not self.scene():
            return

        selection = self.scene().selectedItems()
        if len(selection) > 1:
            return True

        for name in self.base._out_sockets:
            socket = self.base._out_sockets[name]
            for line in socket.lines:
                line.graphic.point_a = line.source.graphic.get_center()
                line.graphic.point_b = line.target.graphic.get_center()

        for name in self.base._in_sockets:
            socket = self.base._in_sockets[name]
            for line in socket.lines:
                line.graphic.point_a = line.source.graphic.get_center()
                line.graphic.point_b = line.target.graphic.get_center()

        return True

    def draw_node(self):

        self._left_over_space = 0
        self._current_socket_pos = 10

        self.rect = qt.QtCore.QRect(0, 0, self.node_width, 40)
        self.setFlag(qt.QGraphicsItem.ItemIsMovable)
        self.setFlag(qt.QGraphicsItem.ItemIsSelectable)

        # Brush.
        self.brush = qt.QBrush()
        self.brush.setStyle(qt.QtCore.Qt.SolidPattern)

        self.brush_color = qt.QColor()

        self.node_text_pen = qt.QPen()
        self.node_text_pen.setStyle(qt.QtCore.Qt.SolidLine)
        self.node_text_pen.setWidth(1)
        self.node_text_pen.setColor(qt.QColor(255, 255, 255, 255))

        self.node_uuid_text_pen = qt.QPen()
        self.node_uuid_text_pen.setStyle(qt.QtCore.Qt.SolidLine)
        self.node_uuid_text_pen.setWidthF(.01)
        self.node_uuid_text_pen.setColor(qt.QColor(70, 70, 70, 255))

        # Pen.
        self.pen = qt.QPen()
        self.pen.setStyle(qt.QtCore.Qt.SolidLine)
        self.pen.setWidth(2)
        self.pen.setColor(qt.QColor(120, 120, 120, 255))

        self.pen_select = qt.QPen()
        self.pen_select.setStyle(qt.QtCore.Qt.SolidLine)
        self.pen_select.setWidth(3)
        self.pen_select.setColor(qt.QColor(255, 255, 255, 255))

        self.pen_run = qt.QPen()
        self.pen_run.setStyle(qt.QtCore.Qt.SolidLine)
        self.pen_run.setWidth(6)
        self.pen_run.setColor(qt.QColor(0, 255, 0, 100))

    def boundingRect(self):
        return qt.QtCore.QRectF(self.rect)

    def paint(self, painter, option, widget):

        self.brush_color.setRgbF(*self._auto_color)
        self.brush.setColor(self.brush_color)

        zoom = self.scene().zoom

        if zoom < .3:
            self.pen_select.setWidth(20)
            self.pen_run.setWidth(30)

        else:
            self.pen_select.setWidth(3)
            self.pen_run.setWidth(6)

        painter.setBrush(self.brush)
        if zoom > .3:

            painter.setPen(self.node_text_pen)
            painter.drawText(35, -5, self.base.name)

        if zoom > 2.2:
            x = self.rect.x()
            y = self.rect.bottom() + 15

            painter.scale(0.5, 0.5)
            painter.setPen(self.node_uuid_text_pen)
            painter.drawText(x, y * 2, self.base.uuid)
            painter.scale(2, 2)

        pen = self.pen

        if self._running:
            pen = self.pen_run
        elif self.isSelected():
            pen = self.pen_select

        painter.setPen(pen)
        painter.drawRoundedRect(self.rect, 5, 5)

    def contextMenuEvent(self, event):
        # self._build_context_menu(event)
        event.setAccepted(True)

    def _update_running(self):
        if self._running:
            self._running = False
            self.update()
            self.timer.stop()

    def add_space(self, item, offset=0):

        y_value = 0
        offset_y_value = 0

        if self._left_over_space:
            y_value += self._left_over_space

            self._left_over_space = 0

        y_value = self._current_socket_pos + offset + offset_y_value

        self.rect = qt.QtCore.QRect(0, 0, self.node_width, y_value + 35)
        item.setY(y_value)

        y_value += 18

        self._current_socket_pos = y_value
        self._left_over_space = offset

        item.setZValue(self._z_value)
        self._z_value -= 1

    def set_running(self, bool_value):
        if bool_value == True:
            self._running = bool_value

            self.update()

        else:
            self.timer.start(50)

    def select(self):
        scene = self.scene()
        scene.clearSelection()

        self.setSelected(True)

        if self.base:
            self.base.rig.select()

    def focus(self):
        scene = self.scene()
        scene.center_on(self)

    def zoom_change(self, zoom):

        children = self.childItems()

        if not children:
            return

        if zoom < .4 and zoom >= .3:
            for child in children:
                if hasattr(child, 'text_item'):
                    if child.text_item and child.text_item.hasFocus():
                        continue
                    if hasattr(child, '_edit_mode'):
                        if child._edit_mode:
                            continue
                if not child.base.item_type == ItemType.SOCKET:

                    if child.isVisible():
                        child.hide()
                else:
                    if not child.isVisible():
                        child.show()
        if zoom < .3:
            for child in children:
                if hasattr(child, 'text_item'):
                    if child.text_item and child.text_item.hasFocus():
                        continue
                    if hasattr(child, '_edit_mode'):
                        if child._edit_mode:
                            continue
                if child.isVisible():
                    child.hide()
        if zoom >= .4:
            for child in children:
                if not child.isVisible():

                    if hasattr(child, 'set_allow_focus'):
                        child.set_allow_focus(False)

                    child.show()

                    if hasattr(child, 'set_allow_focus'):
                        child.set_allow_focus(True)


class BundleGraphicsItem(GraphicsItem):

    def __init__(self, parent=None, base=None):
        super(BundleGraphicsItem, self).__init__(parent, base)

        self.bundle_scene = NodeScene()

    def contextMenuEvent(self, event):
        super(BundleGraphicsItem, self).contextMenuEvent(event)
        self._build_context_menu(event)
        event.setAccepted(True)

    def _build_context_menu(self, event):

        menu = qt_ui.BasicMenu()

        pos = event.scenePos()
        pos2 = qt.QtCore.QPointF(pos)

        scene_rect = self.sceneBoundingRect()
        left_edge_x = scene_rect.left()
        right_edge_x = scene_rect.right()
        pos.setX(left_edge_x)
        pos2.setX(right_edge_x)

        clicked_item_in = self.scene().itemAt(pos, self.scene().views()[0].transform())
        clicked_item_out = self.scene().itemAt(pos2, self.scene().views()[0].transform())

        if clicked_item_in and hasattr(clicked_item_in, 'base'):
            if clicked_item_in.base.item_type == ItemType.SOCKET:
                rename_socket = menu.addAction('Rename IN')
                rename_socket.triggered.connect(partial(self._menu_rename_socket, clicked_item_in.base))
                remove_socket = menu.addAction('Remove IN')
                remove_socket.triggered.connect(partial(self._menu_remove_socket, clicked_item_in.base))

        if clicked_item_out and hasattr(clicked_item_out, 'base'):
            if clicked_item_out.base.item_type == ItemType.SOCKET:
                rename_socket = menu.addAction('Rename OUT')
                rename_socket.triggered.connect(partial(self._menu_rename_socket, clicked_item_out.base))
                remove_socket = menu.addAction('Remove OUT')
                remove_socket.triggered.connect(partial(self._menu_remove_socket, clicked_item_out.base))

        in_menu = menu.addMenu('add IN')
        out_menu = menu.addMenu('add OUT')

        for attr_inst in rigs.AttrType:

            if attr_inst == rigs.AttrType.EVALUATION:
                continue
            if attr_inst == rigs.AttrType.ANY:
                continue
            if attr_inst == rigs.AttrType.TITLE:
                continue
            if attr_inst == rigs.AttrType.MATRIX:
                continue

            name = attr_inst.name
            value = attr_inst.value

            add_in = in_menu.addAction(name)
            add_in.triggered.connect(partial(self._menu_add_in_socket, value))
            add_out = out_menu.addAction(name)
            add_out.triggered.connect(partial(self._menu_add_out_socket, value))

        selected_action = menu.exec_(event.screenPos())

    def _menu_add_in_socket(self, attr_type):

        socket = self.base.add_in_socket('in', '', attr_type)
        self.base._track_socket(socket)

        input_node = self.base.input_node
        if input_node:
            out_socket = input_node.add_out_socket('in', '', attr_type)
            input_node._track_socket(out_socket)

    def _menu_add_out_socket(self, attr_type):
        socket = self.base.add_out_socket('out', '', attr_type)
        self.base._track_socket(socket)

        output_node = self.base.output_node
        if output_node:
            in_socket = output_node.add_in_socket('out', '', attr_type)
            output_node._track_socket(in_socket)

    def _menu_remove_socket(self, socket):
        self.base.remove_socket(socket)

    def _menu_rename_socket(self, socket):
        self.base.rename_socket(socket)


class RerouteGraphicsItem(GraphicsItem):

    def __init__(self, parent=None, base=None):
        super(RerouteGraphicsItem, self).__init__(parent, base)

        self.bundle_scene = NodeScene()

        self.node_height = 30

        self.rect = qt.QtCore.QRect(0, 0, self.node_width, self.node_height)

    def _init_node_width(self):
        return 30

    def paint(self, painter, option, widget):

        self.brush_color.setRgbF(*self._auto_color)
        self.brush.setColor(self.brush_color)

        zoom = self.scene().zoom

        if zoom < .3:
            self.pen_select.setWidth(20)
            self.pen_run.setWidth(30)

        else:
            self.pen_select.setWidth(3)
            self.pen_run.setWidth(6)

        painter.setBrush(self.brush)

        pen = self.pen

        if self._running:
            pen = self.pen_run
        elif self.isSelected():
            pen = self.pen_select

        painter.setPen(pen)
        painter.drawEllipse(self.rect);


class NodeItem(object):
    item_type = ItemType.NODE
    item_name = 'Node'
    path = ''

    def __init__(self, name='', uuid_value=None, rig=None):
        self.invalid = False
        self.uuid = None
        self._current_socket_pos = None
        self._dirty = None
        self.orig_position = [0, 0]

        self._color = self._init_color()

        self.graphic = None
        if not qt.is_batch():
            self.graphic = self._init_graphics_item()
            self.graphic.node_width = self._init_node_width()

        super(NodeItem, self).__init__()

        self.rig = self._init_rig_class_instance()
        self._init_uuid(uuid_value)
        self._dirty = True
        self._signal_eval_targets = False

        if name:
            self.name = name
        else:
            self.name = self.item_name

        self._widgets = []
        self._in_sockets = {}
        self._in_socket_widgets = {}
        self._out_sockets = {}
        self._sockets = {}
        self._dependency = {}
        self._custom_sockets = []

        # if self.graphic:
        self._build_items()

        __nodes__[self.uuid] = self

    def __getattribute__(self, item):
        if item == 'run':
            dirty = object.__getattribute__(self, '_dirty')
            if not dirty:
                return lambda *args, **kwargs: None

        return object.__getattribute__(self, item)

    def _init_uuid(self, uuid_value):

        if self.uuid in uuids:
            uuids.pop(self.uuid)

        if uuid_value:
            self.uuid = uuid_value
        else:
            self.uuid = str(uuid.uuid4())

        uuids[self.uuid] = self

    def _init_rig_class_instance(self):
        return rigs.Base()

    def _init_graphics_item(self):
        return GraphicsItem(base=self)

    def _init_node_width(self):
        return 150

    def _init_color(self):
        return [68, 68, 68, 255]

    def _set_auto_color(self, value):

        if not value:
            return

        if not self.graphic:
            return

        color = list(value[0])
        color_inst = qt.QColor()
        color_inst.setRgbF(color[0], color[1], color[2], 1)
        hue = color_inst.hueF()
        saturation = color_inst.saturationF()
        color_value = color_inst.valueF()
        color_inst = color_inst.fromHsvF(hue, saturation * .3, color_value * .36, 1)

        self.graphic._auto_color = [color_inst.redF(), color_inst.greenF(), color_inst.blueF(), 1]

    def _dirty_run(self, attr_name=None, value=None):
        if 'color' == attr_name:
            self._set_auto_color(value)

        self.dirty = True
        if hasattr(self, 'rig'):
            self.rig.dirty = True

        for out_name in self._out_sockets:

            out_sockets = self.get_outputs(out_name)
            for out_socket in out_sockets:
                out_node = out_socket.get_parent()
                out_socket_name = out_socket.name

                if in_unreal:
                    out_node.set_socket(out_name, value, False)
                else:
                    if out_node.rig.attr.affects_output(out_socket_name):
                        out_node.dirty = True
                        out_node.rig.dirty = True

        if value != None:
            socket = self.get_socket(attr_name)
            socket.value = value

        self._signal_eval_targets = True
        self.run(attr_name)
        self._signal_eval_targets = False

    def _in_widget_run(self, attr_name, attr_value=None, widget=None):
        if not widget:
            widget = self.get_widget(attr_name)

        if attr_value is not None:
            self._set_widget_socket(attr_name, attr_value, widget)
        else:
            self._set_widget_socket(attr_name, widget.value, widget)

        self._dirty_run(attr_name, attr_value)

    def _set_widget_socket(self, name, value, widget):

        if name == 'color':
            self._set_auto_color(value)

        socket = self.get_socket(name)

        if not socket:
            return
        if value == None or value == []:
            return

        socket.value = value
        if widget:
            widget.value = value

    def _disconnect_lines(self):
        other_sockets = {}

        for name in self._in_sockets:
            socket = self._in_sockets[name]
            if not hasattr(socket, 'lines'):
                continue
            for line in socket.lines:
                line.target = None

                if line.source not in other_sockets:
                    other_sockets[line.source] = []

                other_sockets[line.source].append(line)

                self.graphic.scene().removeItem(line.graphic)

            socket.lines = []

        for name in self._out_sockets:
            socket = self._out_sockets[name]
            if not hasattr(socket, 'lines'):
                continue

            for line in socket.lines:
                line.source = None

                if line.target not in other_sockets:
                    other_sockets[line.target] = []

                other_sockets[line.target].append(line)

                self.graphic.scene().removeItem(line.graphic)

            socket.lines = []

        for socket in other_sockets:

            node = socket.get_parent()

            widget = node.get_widget(socket.name)
            if widget:
                widget.set_title_only(False)

            lines = other_sockets[socket]

            for line in lines:
                if line in socket.lines:
                    socket.lines.remove(line)

    def _build_items(self):
        return

    def _add_space(self, item, offset=0):
        if not self.graphic:
            return

        if hasattr(item, 'graphic'):
            item = item.graphic

        self.graphic.add_space(item, offset)

    def _implement_run(self, socket=None):
        return

    def _set_output_values(self):

        if self.rig.has_rig_util() and in_unreal:
            return

        for socket_name in self._out_sockets:

            socket_inst = self._out_sockets[socket_name]

            value = socket_inst.value

            sockets = self.get_outputs(socket_name)

            if sockets:
                for socket in sockets:
                    node = socket.get_parent()
                    node.rig.set_attr(socket.name, value)

    def _dirty_outputs(self):
        if self.rig.has_rig_util() and in_unreal:
            return

        sockets = self._out_sockets

        self._visited_nodes = []

        if sockets:

            for socket_name in sockets:
                self._dirty_out_connection(socket_name)

    def _dirty_out_connection(self, socket_name):
        output_sockets = self.get_outputs(socket_name)

        for socket in output_sockets:
            if not socket:
                continue

            node = socket.get_parent()
            if node in self._visited_nodes:
                continue

            node_socket_name = socket.name

            if node.rig.attr.affects_output(node_socket_name):
                node.dirty = True
                node._dirty_outputs()

            self._visited_nodes.append(node)

    def _track_socket(self, socket):
        if socket.socket_type == SocketType.IN:
            for inc, custom_socket in enumerate(self._custom_sockets):
                if custom_socket.socket_type == SocketType.OUT:
                    self._custom_sockets.insert(inc, socket)
                    return
        self._custom_sockets.append(socket)

    def _get_socket_widget(self, name, data_type):

        widget = None

        if data_type == rigs.AttrType.STRING:
            widget = self.add_string(name)

        if data_type == rigs.AttrType.COLOR:
            widget = self.add_color_picker(name)

        if data_type == rigs.AttrType.BOOL:
            widget = self.add_bool(name)

        if data_type == rigs.AttrType.INT:
            widget = self.add_int(name)

        if data_type == rigs.AttrType.NUMBER:
            widget = self.add_number(name)

        if data_type == rigs.AttrType.VECTOR:
            widget = self.add_vector(name)

        return widget

    def _handle_in_socket_space(self, socket):

        data_type = socket.data_type

        if not self.graphic:
            return

        self._add_space(socket)
        current_space = self.graphic._current_socket_pos

        if data_type == rigs.AttrType.STRING:
            self.graphic._current_socket_pos -= 18

        if data_type == rigs.AttrType.COLOR:
            self.graphic._current_socket_pos -= 30

        if data_type == rigs.AttrType.BOOL:
            self.graphic._current_socket_pos -= 17

        if data_type == rigs.AttrType.INT:
            self.graphic._current_socket_pos -= 17

        if data_type == rigs.AttrType.NUMBER:
            self.graphic._current_socket_pos -= 17

        if data_type == rigs.AttrType.VECTOR:
            self.graphic._current_socket_pos -= 17

        return current_space

    def _handle_out_socket_space(self, socket):
        if not self.graphic:
            return

        self._add_space(socket)

    def _remove_widget(self, widget):
        widget.graphic.setParentItem(None)
        self._widgets.remove(widget)
        del widget.graphic
        del widget

    def _post_build(self):
        """
        Code to run after node is built
        """

    @property
    def dirty(self):
        return self._dirty

    @dirty.setter
    def dirty(self, bool_value):
        self._dirty = bool_value

    def add_top_socket(self, name, value, data_type):

        socket = NodeSocket('top', name, value, data_type)
        socket.set_parent(self)

        if not self.rig.attr.exists(name):
            self.rig.attr.add_in(name, value, data_type)

        self._in_sockets[name] = socket

        return socket

    def add_in_socket(self, name, value, data_type):

        new_name = name

        while new_name in self._in_sockets:
            new_name = util.increment_last_number(new_name, 1)

        name = new_name

        socket = NodeSocket('in', name, value, data_type)
        socket.set_parent(self)

        current_space = self._handle_in_socket_space(socket)

        widget = self._get_socket_widget(name, data_type)

        if widget:
            widget.value = value
            self._in_socket_widgets[name] = widget

            if self.graphic:
                widget.graphic.changed.connect(self._in_widget_run)

        if self.graphic:
            self.graphic._current_socket_pos = current_space

        if not self.rig.attr.exists(name):
            self.rig.attr.add_in(name, value, data_type)

        self._in_sockets[name] = socket

        return socket

    def add_out_socket(self, name, value, data_type):

        new_name = name

        while new_name in self._out_sockets:
            new_name = util.increment_last_number(new_name, 1)

        name = new_name

        socket = NodeSocket('out', name, value, data_type)
        socket.set_parent(self)

        self._handle_out_socket_space(socket)

        if not self.rig.attr.exists(name):
            self.rig.attr.add_out(name, value, data_type)

        self._out_sockets[name] = socket

        return socket

    def add_item(self, name, item_inst=None, track=True):

        attribute = AttributeItem(item_inst)
        attribute.name = name
        attribute.set_parent(self)

        if track:
            self._widgets.append(attribute)
            self._sockets[name] = attribute

        if self.path != 'Rig':
            self.rig.attr.add_update_output(name)

        return attribute

    def add_bool(self, name):
        widget = None
        if self.graphic:
            widget = BoolGraphicItem(self.graphic)

        attribute_item = self.add_item(name, widget)

        self._add_space(widget, 2)

        return attribute_item

    def add_int(self, name):
        widget = None
        if self.graphic:

            widget = IntGraphicItem(self.graphic)

        attribute_item = self.add_item(name, widget)

        self._add_space(widget)

        return attribute_item

    def add_number(self, name):
        widget = None
        if self.graphic:
            widget = NumberGraphicItem(self.graphic)

        attribute_item = self.add_item(name, widget)

        self._add_space(widget)

        return attribute_item

    def add_vector(self, name):
        widget = None
        if self.graphic:
            widget = VectorGraphicItem(self.graphic, 105)

        attribute_item = self.add_item(name, widget)

        self._add_space(widget)

        return attribute_item

    def add_string(self, name):
        widget = None

        if self.graphic:
            rect = self.graphic.boundingRect()
            width = rect.width()
            widget = StringItem(self.graphic, width - 20)

        attribute_item = self.add_item(name, widget)

        self._add_space(widget)

        return attribute_item

    def add_color_picker(self, name, width=40, height=14):
        widget = None
        if self.graphic:
            widget = ColorPickerItem(self.graphic, width, height)

        attribute_item = self.add_item(name, widget)

        self._add_space(widget)

        return attribute_item

    def add_title(self, name):
        widget = None
        if self.graphic:
            widget = TitleItem(self.graphic)

        attribute_item = self.add_item(name, widget, track=False)
        self._add_space(widget, 3)

        return attribute_item

    @util_ramen.decorator_auto_compile_off
    @util_ramen.decorator_undo('Delete Node')
    def delete(self):

        self._disconnect_lines()

        if self.graphic:

            if not self.graphic.scene():
                return

            view = self.graphic.scene().view

            self.graphic.scene().removeItem(self.graphic)

            if view:
                if hasattr(view, 'base'):
                    view = view.base
                view.remove([self])

        self.rig.delete()

        self.invalid = True

    def get_widget(self, name):

        for widget in self._widgets:
            if widget.name == name:
                return widget

    def get_widgets(self):
        return self._widgets

    def set_socket(self, name, value, run=False):
        socket = self.get_socket(name)

        if not socket:
            return

        socket.value = value

        widget = self.get_widget(name)
        if widget:
            widget.value = value

        if auto_update:
            if run:
                self.dirty = True
                self.rig.dirty = True
                self.run()

            if in_unreal:
                self.rig.set_attr(name, value)

    def has_socket(self, name):
        sockets = self.get_all_sockets()
        if name in sockets:
            return True
        return False

    def has_in_socket(self, name):
        if name in self._in_sockets:
            return True
        return False

    def has_out_socket(self, name):
        if name in self._out_sockets:
            return True
        return False

    def remove_socket(self, socket):

        socket.remove_lines()

        if hasattr(socket, 'graphic'):
            socket.graphic.setParentItem(None)
            del socket.graphic

        socket_index = next((i for i, socket_item in enumerate(self._custom_sockets) if  socket_item.name == socket.name), -1)

        custom = False
        if socket in self._custom_sockets:
            custom = True
            self._custom_sockets.remove(socket)

        if socket.socket_type == SocketType.IN:
            if socket.name in self._in_sockets:
                del(self._in_sockets[socket.name])
                if socket.name in self._in_socket_widgets:
                    widget = self._in_socket_widgets[socket.name]
                    self._remove_widget(widget)
                    self._in_socket_widgets.pop(socket.name)
        elif socket.socket_type == SocketType.OUT:
            if socket.name in self._out_sockets:
                del(self._out_sockets[socket.name])

        if custom:
            for socket_inst in self._custom_sockets[socket_index:]:
                y_value = socket_inst.graphic.y()
                socket_inst.graphic.setY(y_value - 18)

                if socket_inst.name in self._in_socket_widgets:
                    widget = self._in_socket_widgets[socket_inst.name]
                    y_value = widget.graphic.y()
                    widget.graphic.setY(y_value - 18)

        self.graphic._current_socket_pos -= 18
        bottom = self.graphic.rect.bottom()
        self.graphic.rect.setBottom(bottom - 18)

    def rename_socket(self, socket, new_name=None):

        orig_name = socket.name

        in_socket = False
        if socket.socket_type == SocketType.IN:
            in_socket = True

        if not new_name:
            scene = socket.graphic.scene()
            parent_window = None
            if scene and scene.views():
                view = scene.views()[0]

                parent_window = view.window()

            if parent_window:
                new_name = qt_ui.get_new_name('New name', parent_window, socket.name)

        while new_name in self._in_sockets:
            new_name = util.increment_last_number(new_name, 1)

        socket.name = new_name

        if in_socket:
            self._in_sockets[socket.name] = socket
            self._in_sockets.pop(orig_name)
            if orig_name in self._in_socket_widgets:
                widget = self._in_socket_widgets[orig_name]
                widget.name = new_name
                self._in_socket_widgets[new_name] = widget
                self._in_socket_widgets.pop(orig_name)
        else:
            self._out_sockets[socket.name] = socket
            self._out_sockets.pop(orig_name)

        return socket.name

    def get_socket(self, name):
        sockets = self.get_all_sockets()
        if name in sockets:
            socket = sockets[name]
            return socket

    def get_all_sockets(self):
        sockets = {}
        sockets.update(self._sockets)
        sockets.update(self._in_sockets)
        sockets.update(self._out_sockets)

        return sockets

    def get_socket_value(self, name):
        socket = self.get_socket(name)
        return socket.value

    def get_inputs(self, name=None, return_node_line=False):
        """
        Get sockets connected to input
        """

        found = []

        if name:
            if not name in self._in_sockets:
                return found

            socket_inst = self._in_sockets[name]
            for line in socket_inst.lines:
                if return_node_line:
                    found.append(line)
                else:
                    found.append(line.source)

        else:
            for name in self._in_sockets:
                socket_inst = self._in_sockets[name]
                for line in socket_inst.lines:
                    if return_node_line:
                        found.append(line)
                    else:
                        found.append(line.source)

        return found

    def get_outputs(self, name=None, return_node_line=False):
        """
        Get sockets connected to outputs
        """
        found = []

        if name:
            for out_name in self._out_sockets:
                socket = self._out_sockets[out_name]

                if socket.name == name:

                    for line in socket.lines:
                        if return_node_line:
                            found.append(line)
                        else:
                            found.append(line.target)
        else:
            if self._out_sockets:

                for name in self._out_sockets:
                    socket_inst = self._out_sockets[name]
                    for line in socket_inst.lines:
                        if return_node_line:
                            found.append(line)
                        else:
                            found.append(line.target)

        return found

    def get_input_connected_nodes(self, name=None):
        """
        Get nodes connected to input
        """
        found = []
        for socket_name in self._in_sockets:
            if name:
                if not name == socket_name:
                    continue
            socket = self._in_sockets[socket_name]
            for line in socket.lines:
                if line.source:
                    found.append(line.source.get_parent())
                else:
                    util.warning('line has no source: %s' % line)

        return found

    def get_output_connected_nodes(self, name=None, input_name=None):
        """
        Get nodes connected to output
        """
        found = []
        for socket_name in self._out_sockets:
            if name:
                if not name == socket_name:
                    continue
            socket = self._out_sockets[socket_name]
            for line in socket.lines:
                if line.target:
                    if input_name:
                        if input_name != line.target.name:
                            continue
                    found.append(line.target.get_parent())
                else:
                    util.warning('line has no target: %s' % line)

        return found

    def run_inputs(self):

        sockets = dict(self._in_sockets)

        if sockets:
            if 'Eval IN' in sockets:
                self.run_in_connection('Eval IN')
                sockets.pop('Eval IN')
            for socket_name in sockets:
                self.run_in_connection(socket_name)

    def run_outputs(self):

        if self.rig.has_rig_util() and in_unreal:
            return

        sockets = dict(self._out_sockets)

        self._visited_nodes = []

        if sockets:

            if self.has_socket('Eval OUT'):
                self.run_out_connection('Eval OUT')

            for socket_name in sockets:
                if socket_name == 'Eval OUT':
                    continue
                self.run_out_connection(socket_name)

    def run_in_connection(self, socket_name):
        input_sockets = self.get_inputs(socket_name)

        for socket in input_sockets:
            if not socket:
                continue

            node = socket.get_parent()

            if in_unreal and node.rig.has_rig_util():
                continue

            if node.dirty:
                node.run(send_output=False)

            value = socket.value

            if 'color' == socket_name:
                self._set_auto_color(value)

            current_socket = self.get_socket(socket_name)
            current_socket.value = value

            if hasattr(self, 'rig'):
                self.load_rig()
                self.rig.attr.set(socket_name, value)

    def run_out_connection(self, socket_name, send_output=True):
        # current_socket.value = value

        output_sockets = self.get_outputs(socket_name)

        for socket in output_sockets:
            if not socket:
                continue

            node = socket.get_parent()
            if node in self._visited_nodes:
                continue

            node.dirty = True
            node.run(send_output=send_output)

            self._visited_nodes.append(node)

    def run(self, socket=None, send_output=True):

        run_inputs = True
        run_outputs = True

        self.dirty = False

        if self.graphic:
            self.graphic.set_running(True)

        if run_inputs:
            self.run_inputs()

        self._implement_run(socket)
        if self.graphic:
            self.graphic.set_running(False)

        if not auto_update:
            run_outputs = False

        if send_output:
            if run_outputs:
                items = get_all_nodes(self)
                nodes = get_node_eval_order(items)

                run_output = False

                if socket:
                    self._set_output_values()
                    if self.rig.attr.affects_output(socket):
                        run_output = True

                if run_output:
                    self._dirty_outputs()

                    for node in nodes:
                        if node.dirty:
                            node.run(send_output=False)

        if socket:
            util.show('\tDone: %s.%s' % (self.__class__.__name__, socket))
        else:
            util.show('\tDone: %s' % self.__class__.__name__)

    def store(self):

        if self.graphic:
            position = [self.graphic.pos().x(), self.graphic.pos().y()]
        else:
            position = self.orig_position

        util.show('Store Node: %s    %s' % (self.item_name, self.uuid))

        item_dict = OrderedDict()
        item_dict['name'] = self.item_name
        item_dict['uuid'] = self.uuid
        item_dict['type'] = self.item_type
        item_dict['position'] = position
        item_dict['widget_value'] = OrderedDict()
        for widget in self._widgets:
            name = widget.name
            value = widget.value

            data_type = widget.data_type

            item_dict['widget_value'][name] = OrderedDict()
            item_dict['widget_value'][name]['value'] = value
            item_dict['widget_value'][name]['data_type'] = data_type

        item_dict['custom_sockets'] = OrderedDict()

        for socket in self._custom_sockets:
            name = socket.name
            socket_type = socket.socket_type
            data_type = socket.data_type

            item_dict['custom_sockets'][name] = [socket_type, data_type]

        return item_dict

    def load(self, item_dict):

        self.name = item_dict['name']
        self._init_uuid(item_dict['uuid'])
        self.rig.uuid = self.uuid

        util.show('Load Node: %s    %s' % (self.name, self.uuid))
        position = item_dict['position']
        self.orig_position = position

        if self.graphic:
            self.graphic.setPos(qt.QtCore.QPointF(position[0], position[1]))

        for widget_name in item_dict['widget_value']:
            value = item_dict['widget_value'][widget_name]['value']
            widget = self.get_widget(widget_name)

            self._set_widget_socket(widget_name, value, widget)

            self.rig.attr.set(widget_name, value)

        if 'custom_sockets' in item_dict:
            for socket_name in item_dict['custom_sockets']:
                data = item_dict['custom_sockets'][socket_name]
                socket_type = data[0]
                data_type = data[1]
                socket = None
                if socket_type == SocketType.IN:
                    socket = self.add_in_socket(socket_name, None, data_type)
                if socket_type == SocketType.OUT:
                    socket = self.add_out_socket(socket_name, None, data_type)

                if socket:
                    self._track_socket(socket)

    def load_rig(self):
        return


class BundleItem(NodeItem):
    item_type = ItemType.BUNDLE
    item_name = 'Bundle'
    path = 'Utility'

    def __init__(self, name='', uuid_value=None, rig=None):
        super(BundleItem, self).__init__(name, uuid_value, rig)

        self.bundle_platform_nodes = []
        self.children = []
        self.input_node = None
        self.output_node = None

    def _build_items(self):
        description = self.add_string('Descriptpion')
        self.description = description

    def _init_graphics_item(self):
        return BundleGraphicsItem(base=self)

    def _init_input_node(self):

        pos = qt.QtCore.QPointF(-800, 0)
        item = self.graphic.bundle_scene.view.add_rig_item(ItemType.INPUT, pos)
        self.input_node = item
        item.bundle = self
        self.graphic.bundle_scene.addItem(item.graphic)

    def _init_output_node(self):

        pos = qt.QtCore.QPointF(800, 0)
        item = self.graphic.bundle_scene.view.add_rig_item(ItemType.OUTPUT, pos)
        self.output_node = item
        item.bundle = self
        self.graphic.bundle_scene.addItem(item.graphic)

    def _handle_input_connection(self, item, items, inputs, visited=None):

        to_new_scene = []

        if not visited:
            visited = []

        for in_socket in inputs:

            for in_socket_line in in_socket.lines:

                target_socket = in_socket_line.target

                if not target_socket.parent == item:
                    continue

                source_socket = in_socket
                source_item = source_socket.parent

                if source_item in items:
                    to_new_scene.append(in_socket_line)
                    continue

                # target_socket = in_socket_line.target
                name = target_socket.name
                node_name = 'IN %s' % name
                value = target_socket.value
                data_type = target_socket.data_type

                if source_socket in visited:
                    socket = self.get_socket(node_name)
                    out_socket = self.input_node.get_socket(node_name)

                    if socket:
                        socket.remove_line(in_socket_line)
                    target_socket.remove_line(in_socket_line)
                    in_socket_line.delete()

                else:
                    socket = self.add_in_socket(node_name, value, data_type)
                    out_socket = self.input_node.add_out_socket(node_name, value, data_type)

                    self._track_socket(socket)
                    self.input_node._track_socket(out_socket)

                    socket.lines.append(in_socket_line)

                    in_socket_line.target = socket
                    visited.append(source_socket)

                if not socket:
                    continue

                node_name = socket.name

                socket.graphic.update_lines()

                line = self.graphic.bundle_scene.view.connect_sockets(self.input_node, node_name, item, name)
                if line:
                    self.graphic.bundle_scene.addItem(line.graphic)

        for item in to_new_scene:
            self.graphic.bundle_scene.addItem(item.graphic)

        return visited

    def _handle_output_connection(self, item, items, outputs, visited):

        if not visited:
            visited = []

        source_socket = outputs[0].lines[0].source
        source_item = source_socket.parent
        if not source_item in items:
            return

        socket = None
        to_new_scene = []

        for out_socket in outputs:

            for out_socket_line in out_socket.lines:

                source_socket = out_socket_line.source

                target_socket = out_socket_line.target
                target_item = target_socket.parent

                if target_item in items:
                    to_new_scene.append(out_socket_line)
                    continue

                source_socket = out_socket_line.source

                name = source_socket.name
                node_name = 'OUT %s' % name
                value = source_socket.value
                data_type = source_socket.data_type

                if not socket:
                    socket = self.add_out_socket(node_name, value, data_type)
                    self._track_socket(socket)

                out_socket_line._source = socket
                socket.lines.append(out_socket_line)
                source_socket.remove_from_line(out_socket_line)

                socket.graphic.update_lines()
                source_socket.graphic.update_lines()

                if source_socket in visited:
                    pass
                else:
                    node_name = socket.name

                    in_socket = self.output_node.add_in_socket(node_name, value, data_type)
                    self.output_node._track_socket(in_socket)

                    line = self.graphic.bundle_scene.view.connect_sockets(item, name, self.output_node, node_name)
                    if line:
                        self.graphic.bundle_scene.addItem(line.graphic)

                    visited.append(source_socket)

        for item in to_new_scene:
            self.graphic.bundle_scene.addItem(item.graphic)

        return visited

    def _handle_unreal_input_connections(self):

        item = self.input_node
        outputs = item.get_outputs()

        if not outputs:
            return

        for output_socket in outputs:

            out_line = output_socket.lines[0]
            target_socket = out_line.target
            target_item = target_socket.parent

            if not is_rig(target_item):
                continue
            if not hasattr(target_item, 'rig'):
                continue

            source_socket = out_line.source
            source_name = source_socket.name

            in_lines = self.get_inputs(source_name, return_node_line=True)

            for bundle_in_line in in_lines:

                bundle_source_socket = bundle_in_line.source
                bundle_source_item = bundle_source_socket.parent
                bundle_source_name = bundle_source_socket.name

                if type(bundle_source_item) == BundleItem:
                    found_bundle_socket = bundle_source_item.output_node.get_socket(bundle_source_name)

                    lines = found_bundle_socket.lines
                    if lines:
                        found_bundle_source_socket = lines[0].source
                        bundle_source_item = found_bundle_source_socket.parent
                        bundle_source_name = found_bundle_source_socket.name

                for solve_type in rigs_unreal.SolveType:
                    if hasattr(bundle_source_item.rig, 'rig_util'):
                        source_node = bundle_source_item.rig.rig_util.solve_dict[solve_type]['node']
                        controller = bundle_source_item.rig.rig_util.solve_dict[solve_type]['controller']
                        target_node = target_item.rig.rig_util.solve_dict[solve_type]['node']
                        target_name = target_socket.name
                        unreal_lib.graph.add_link(source_node, bundle_source_name, target_node, target_name, controller)

    def _handle_unreal_output_connections(self):

        item = self.output_node

        inputs = item.get_inputs()

        if not inputs:
            return

        for input_socket in inputs:
            in_line = input_socket.lines[0]
            source_socket = in_line.source
            source_item = source_socket.parent
            if not is_rig(source_item):
                continue
            if not hasattr(source_item, 'rig'):
                continue

            target_socket = in_line.target
            target_name = target_socket.name

            out_lines = self.get_outputs(target_name, return_node_line=True)
            for bundle_out_line in out_lines:

                bundle_target_socket = bundle_out_line.target
                bundle_target_item = bundle_target_socket.parent
                bundle_target_name = bundle_target_socket.name

                if type(bundle_target_item) == BundleItem:
                    other_bundle_item = bundle_target_item.input_node
                    other_outputs = other_bundle_item.get_outputs(bundle_target_name, return_node_line=True)
                    for other_output_line in other_outputs:

                        bundle_target_socket = other_output_line.target
                        bundle_target_item = bundle_target_socket.parent
                        bundle_target_name = bundle_target_socket.name

                        for solve_type in rigs_unreal.SolveType:
                            source_node = source_item.rig.rig_util.solve_dict[solve_type]['node']
                            controller = source_item.rig.rig_util.solve_dict[solve_type]['controller']
                            if hasattr(bundle_target_item.rig, 'rig_util'):
                                target_node = bundle_target_item.rig.rig_util.solve_dict[solve_type]['node']

                                unreal_lib.graph.add_link(source_node, source_socket.name, target_node, bundle_target_name, controller)

                else:
                    for solve_type in rigs_unreal.SolveType:
                        source_node = source_item.rig.rig_util.solve_dict[solve_type]['node']
                        controller = source_item.rig.rig_util.solve_dict[solve_type]['controller']
                        target_node = bundle_target_item.rig.rig_util.solve_dict[solve_type]['node']

                        unreal_lib.graph.add_link(source_node, source_socket.name, target_node, bundle_target_name, controller)

    def _add_items(self, items):

        inputs = []
        outputs = []
        in_visited = []
        out_visited = []

        for item in items:

            inputs = item.get_inputs()

            outputs = item.get_outputs()
            self.graphic.bundle_scene.addItem(item.graphic)

            if inputs:
                visited_inputs = self._handle_input_connection(item, items, inputs, in_visited)
                in_visited += visited_inputs

            if outputs:
                visited_outputs = self._handle_output_connection(item, items, outputs, out_visited)
                out_visited += visited_outputs

    def _fix_unreal_connections(self, items=None):
        if not items:
            items = self.get_children_nodes()

        if not items:
            return

        self._handle_unreal_input_connections()
        self._handle_unreal_output_connections()

    def _init_unreal_collapse_node(self, items=None):

        if not items:
            items = self.get_children_nodes()

        self.bundle_platform_nodes = []

        if not items:
            return

        self.collapse_node(items)

    def _get_unreal_nodes(self, items):
        rig_items = filter_rigs(items)
        construct_nodes = []
        forward_nodes = []
        backward_nodes = []

        for rig_item in rig_items:
            rig_util = rig_item.rig.rig_util
            if rig_util.is_built():
                construct_nodes.append(
                    unreal_lib.graph.n(rig_util.solve_dict[rigs_unreal.SolveType.CONSTRUCT]['node']))
                forward_nodes.append(
                    unreal_lib.graph.n(rig_util.solve_dict[rigs_unreal.SolveType.FORWARD]['node']))
                backward_nodes.append(
                    unreal_lib.graph.n(rig_util.solve_dict[rigs_unreal.SolveType.BACKWARD]['node']))

        nodes = [construct_nodes, forward_nodes, backward_nodes]

        return nodes

    def collapse_comment(self, items):
        controllers = unreal_lib.graph.get_controllers()

        nodes = self._get_unreal_nodes(items)

        for control, control_nodes in zip(controllers, nodes):

            unreal_lib.graph.comment_nodes(control_nodes, control, 'v: bundle')

    def collapse_node(self, items):

        controllers = unreal_lib.graph.get_controllers()
        control_rig = unreal_lib.graph.get_current_control_rig()

        nodes = self._get_unreal_nodes(items)

        for control, control_nodes in zip(controllers, nodes):

            node = None
            # node gets created fine but need to find it
            try:
                node = control.collapse_nodes(control_nodes, 'bundle', False, is_aggregate=False)
            except:
                pass

            if not node:

                graph = control.get_graph()
                all_nodes = graph.get_nodes()
                node = all_nodes[-1]

            if node:
                description = self.description.value
                description = description[0]

                if not description:
                    description = 'bundle'
                control.rename_node(node, description, False)

                self.bundle_platform_nodes.append(node)

        for node in self.bundle_platform_nodes:
            graph = node.get_contained_graph()

            controller = control_rig.get_or_create_controller(graph)
            controller.add_exposed_pin(
                                        pin_name='uuid',
                                        direction=unreal.RigVMPinDirection.INPUT,
                                        cpp_type='FString',
                                        cpp_type_object_path='',
                                        default_value=self.uuid)

        self.update_position()

    def _post_create(self):
        super(BundleItem, self)._post_build()

        if qt.is_batch():
            return

        scene = self.graphic.scene()
        items = scene.selectedItems()
        items = [item.base for item in items]

        self._init_input_node()
        self._init_output_node()

        self._add_items(items)

        self.update_position()

    def _implement_run(self, socket=None):
        pass

    @util_ramen.decorator_auto_compile_off
    @util_ramen.decorator_undo('Delete Node')
    def delete(self):

        children = self.get_children()
        for child in children:
            if hasattr(child, 'delete'):
                child.delete()

        if self.input_node:
            self.input_node.delete()
            self.input_node = None
        if self.output_node:
            self.output_node.delete()
            self.output_node = None

        super().delete()

    def remove_socket(self, socket):

        input_socket = self.input_node.get_socket(socket.name)
        output_socket = self.output_node.get_socket(socket.name)

        super().remove_socket(socket)

        if input_socket:
            self.input_node.remove_socket(input_socket)
        if output_socket:
            self.output_node.remove_socket(output_socket)

    def rename_socket(self, socket):
        input_socket = self.input_node.get_socket(socket.name)
        output_socket = self.output_node.get_socket(socket.name)

        new_name = super().rename_socket(socket)

        if input_socket:
            self.input_node.rename_socket(input_socket, new_name)
        if output_socket:
            self.output_node.rename_socket(output_socket, new_name)

    def add_child(self, child_item):
        self.children.append(child_item)

    def get_children(self):

        children = []

        if self.graphic:
            children = [self.input_node, self.output_node]
            items = self.graphic.bundle_scene.items()
            found = [item.base for item in items if hasattr(item, 'base')]

            children += found
        else:
            children = self.children

        return children

    def get_children_nodes(self):

        children = self.get_children()
        children = filter_nonregistered(children)

        return children

    def get_children_platform(self):

        if in_unreal:
            return self.bundle_platform_nodes

    def store(self):

        item_dict = super(BundleItem, self).store()

        children = self.get_children()

        children = [item.uuid for item in children if hasattr(item, 'uuid')]

        item_dict['children'] = children
        item_dict['input_node'] = self.input_node.uuid
        item_dict['output_node'] = self.output_node.uuid

        return item_dict

    def load(self, item_dict):
        super(BundleItem, self).load(item_dict)

        children = item_dict['children']
        input_node = item_dict['input_node']
        output_node = item_dict['output_node']

        for child_uuid in children:
            child_inst = uuids[child_uuid]
            if not qt.is_batch():
                self.graphic.bundle_scene.addItem(child_inst.graphic)

            if child_uuid == input_node:
                self.input_node = child_inst
            if child_uuid == output_node:
                self.output_node = child_inst

            child_inst.bundle = self
            self.add_child(child_inst)

    def update_position(self):

        if not self.graphic:
            return

        spacing = 1
        offset = 0
        scale_x = 1
        scale_y = 1
        position = [0, 0]

        if in_unreal:
            spacing = 2

        if in_houdini:
            spacing = .01
            scale_y = -1

        if self.rig.has_rig_util():
            self.rig.load()

        if not self.rig.is_valid():
            # TODO: need to add rig.is_valid for houdini
            if not in_houdini:
                return

        if self.graphic:
            position = [self.graphic.pos().x(), self.graphic.pos().y()]
        else:
            position = self.orig_position

        offset_position = (position[0] - offset) * spacing * scale_x, (position[1] - offset) * spacing * scale_y

        if in_unreal:
            controllers = unreal_lib.graph.get_controllers()

            nodes = self.bundle_platform_nodes

            for controller, node in zip(controllers, nodes):
                node_name = node.get_name()
                if not node_name:
                    continue
                controller.set_node_position_by_name(node_name, unreal.Vector2D(offset_position[0], offset_position[1]), False)


class RerouteItem(NodeItem):
    item_type = ItemType.REROUTE
    item_name = 'Reroute'
    path = 'Utility'

    def __init__(self, name='', uuid_value=None, rig=None):
        super().__init__(name, uuid_value, rig)

        self.in_socket = self.add_in_socket('input', '', rigs.AttrType.ANY)
        self.out_socket = self.add_out_socket('output', '', rigs.AttrType.ANY)

        self.in_socket.graphic.set_draw_name(False)
        self.out_socket.graphic.set_draw_name(False)

        self.in_socket.graphic.color = qt.QColor(200, 200, 200, 255)
        self.out_socket.graphic.color = qt.QColor(200, 200, 200, 255)

    def _init_graphics_item(self):
        return RerouteGraphicsItem(base=self)

    def _add_space(self, item, offset=0):
        if not self.graphic:
            return

        if hasattr(item, 'graphic'):
            item = item.graphic

        self.graphic.add_space(item, offset)
        return

    def _handle_in_socket_space(self, socket):
        if not self.graphic:
            return

        socket.graphic.setX(0)
        socket.graphic.setY(5)

    def _handle_out_socket_space(self, socket):
        if not self.graphic:
            return

        socket.graphic.setX(-125)
        socket.graphic.setY(0)

    def _implement_run(self, socket=None):

        socket_value = self.get_socket('input').value
        socket_output = self.get_socket('output')
        socket_output.value = socket_value


class InputItem(NodeItem):
    item_type = ItemType.INPUT
    item_name = 'Input'
    path = 'Utility'

    def _implement_run(self, socket=None):

        in_lines = self.bundle.get_inputs(return_node_line=True)

        for in_line in in_lines:
            value = in_line.source.value

            in_line.target.value = value

            name = in_line.target.name

            out_lines = self.get_outputs(name, return_node_line=True)

            if out_lines:
                out_lines[0].source.value = value


class OutputItem(NodeItem):
    item_type = ItemType.OUTPUT
    item_name = 'Output'
    path = 'Utility'

    def _implement_run(self, socket=None):
        in_lines = self.get_inputs(return_node_line=True)

        for in_line in in_lines:

            for in_line in in_lines:
                value = in_line.source.value

                name = in_line.target.name
                in_line.target.value = value

                out_bundle_lines = self.bundle.get_outputs(name, return_node_line=True)
                if out_bundle_lines:
                    out_bundle_lines[0].source.value = value


class ColorItem(NodeItem):
    item_type = ItemType.COLOR
    item_name = 'Color'
    path = 'Data'

    def _init_node_width(self):
        return 100

    def _build_items(self):

        if self.graphic:
            self.graphic._current_socket_pos = -5

        picker = self.add_color_picker('color value', 50, 30)
        picker.data_type = rigs.AttrType.COLOR

        self.picker = picker

        if picker.graphic:

            picker.graphic.title_show = False
            picker.graphic.changed.connect(self._color_changed)

        self.add_out_socket('color', None, rigs.AttrType.COLOR)

    def _color_changed(self, name, color):

        self.color = color
        self.value = color
        self.picker.value = color

        self._dirty_run(name)

    def _implement_run(self, socket=None):
        socket = self.get_socket('color')
        if hasattr(self, 'color') and self.color:
            socket.value = self.color
        else:
            socket.value = self.picker.value

        update_socket_value(socket, eval_targets=self._signal_eval_targets)


class CurveShapeItem(NodeItem):
    item_type = ItemType.CURVE_SHAPE
    item_name = 'Platform Curve Shape'
    path = 'Data'

    def _init_node_width(self):
        return 180

    def _build_items(self):

        if self.graphic:
            self.graphic._current_socket_pos = 5

        shapes = rigs_maya.Control.get_shapes()

        shapes.insert(0, 'Default')
        self.add_title('Maya')

        maya_widget = self.add_string('Maya')
        maya_widget.data_type = rigs.AttrType.STRING
        self._maya_curve_entry_widget = maya_widget

        if maya_widget.graphic:

            maya_widget.graphic.set_completion_examples(shapes[:-1])
            maya_widget.graphic.set_placeholder('Maya Curve Name')

            maya_widget.graphic.changed.connect(self._dirty_run)

        unreal_items = unreal_lib.core.get_unreal_control_shapes()

        self.add_title('Unreal')
        unreal_widget = self.add_string('Unreal Shape Name')
        unreal_widget.data_type = rigs.AttrType.STRING
        self._unreal_curve_entry_widget = unreal_widget

        if unreal_widget.graphic:
            unreal_widget.graphic.set_completion_examples(unreal_items)
            unreal_widget.graphic.changed.connect(self._dirty_run)

        self.add_out_socket('curve_shape', [], rigs.AttrType.STRING)

    def _implement_run(self, socket=None):

        curve = None

        if in_maya:
            curve = self._maya_curve_entry_widget.value
        if in_unreal:
            curve = self._unreal_curve_entry_widget.value

        if not curve:
            curve = 'Default'

        socket = self.get_socket('curve_shape')
        socket.value = curve

        update_socket_value(socket, eval_targets=self._signal_eval_targets)


class UniformCurveShapeItem(NodeItem):
    item_type = ItemType.UNIFORM_CURVE_SHAPE
    item_name = 'Uniform Curve Shape'
    path = 'Data'

    def _init_node_width(self):
        return 180

    def _build_items(self):

        if self.graphic:
            self.graphic._current_socket_pos = 5

        shapes = util_ramen.get_uniform_shape_names()

        shapes.insert(0, 'Default')

        widget = self.add_string('Uniform Shape Name')
        widget.data_type = rigs.AttrType.STRING
        self._curve_entry_widget = widget

        if widget.graphic:

            widget.graphic.set_completion_examples(shapes)
            widget.graphic.changed.connect(self._dirty_run)

        self.add_out_socket('curve_shape', [], rigs.AttrType.STRING)

    def _implement_run(self, socket=None):

        curve = self._curve_entry_widget.value

        if curve:
            socket = self.get_socket('curve_shape')

            if in_unreal:
                curve = self._get_unreal_shape_name(curve)
            if in_maya:
                curve = self._get_maya_shape_name(curve)

            socket.value = curve

            update_socket_value(socket, eval_targets=self._signal_eval_targets)

    def _get_unreal_shape_name(self, names):

        found = []

        for name in names:

            if name.startswith('Cube_'):
                name = name.replace('Cube_', 'Box_', 1)

            found.append(name)

        return found

    def _get_maya_shape_name(self, names):

        found = []
        for name in names:
            split_name = name.split('_')
            name = split_name[0].lower()
            name = 'u_' + name
            found.append(name)

        return found


class PlatformVectorItem(NodeItem):
    item_type = ItemType.PLATFORM_VECTOR
    item_name = 'Platform Vector'
    path = 'Data'

    def _init_node_width(self):
        return 180

    def _build_items(self):
        if self.graphic:
            self.graphic._current_socket_pos = 5

        self.add_title('Maya')

        self.add_in_socket('Maya Vector', [[0.0, 0.0, 0.0]], rigs.AttrType.VECTOR)

        self.add_title('Unreal')
        self.add_in_socket('Unreal Vector', [[0.0, 0.0, 0.0]], rigs.AttrType.VECTOR)

        self.add_title('Output')
        self.add_out_socket('Vector', [], rigs.AttrType.VECTOR)

    def _implement_run(self, socket=None):

        if in_maya:
            socket = self.get_socket('Maya Vector')
        elif in_unreal:
            socket = self.get_socket('Unreal Vector')
        else:
            return

        out = self.get_socket('Vector')
        out.value = socket.value
        update_socket_value(out, eval_targets=self._signal_eval_targets)


class TransformVectorItem(NodeItem):
    item_type = ItemType.TRANSFORM_VECTOR
    item_name = 'Platform Transform Vector'
    path = 'Data'

    def _init_node_width(self):
        return 180

    def _build_items(self):
        if self.graphic:
            self.graphic._current_socket_pos = 5

        self.add_title('Maya')

        self.add_in_socket('Maya Translate', [[0.0, 0.0, 0.0]], rigs.AttrType.VECTOR)
        self.add_in_socket('Maya Rotate', [[0.0, 0.0, 0.0]], rigs.AttrType.VECTOR)
        self.add_in_socket('Maya Scale', [[1.0, 1.0, 1.0]], rigs.AttrType.VECTOR)

        self.add_title('Unreal')
        self.add_in_socket('Unreal Translate', [[0.0, 0.0, 0.0]], rigs.AttrType.VECTOR)
        self.add_in_socket('Unreal Rotate', [[0.0, 0.0, 0.0]], rigs.AttrType.VECTOR)
        self.add_in_socket('Unreal Scale', [[1.0, 1.0, 1.0]], rigs.AttrType.VECTOR)

        self.add_title('Output')

        self.add_out_socket('Translate', [], rigs.AttrType.VECTOR)
        self.add_out_socket('Rotate', [], rigs.AttrType.VECTOR)
        self.add_out_socket('Scale', [], rigs.AttrType.VECTOR)

    def _implement_run(self, socket=None):

        sockets = []

        parts = ['Translate', 'Rotate', 'Scale']

        out_dict = {'Translate':self.get_socket('Translate'),
                    'Rotate':self.get_socket('Rotate'),
                    'Scale':self.get_socket('Scale')}

        if not socket:

            for part in parts:
                if in_unreal:
                    platform_socket = 'Unreal ' + part
                else:
                    platform_socket = 'Maya ' + part
                sockets.append((part, platform_socket))

        if socket:
            for part in parts:
                if socket.find(part) > -1:
                    if in_unreal:
                        platform_socket = 'Unreal ' + part
                    else:
                        platform_socket = 'Maya ' + part
                    sockets.append((part, platform_socket))
                    break

        for part_socket in sockets:
            part = part_socket[0]
            platform_socket = part_socket[1]

            out = out_dict[part]
            out.value = self.get_socket(platform_socket).value
            update_socket_value(out, eval_targets=self._signal_eval_targets)


class StringNode(NodeItem):
    item_type = ItemType.STRING
    item_name = 'String'
    path = 'Data'

    def _build_items(self):
        string_item = self.add_string('string')
        if self.graphic:
            string_item.graphic.set_placeholder('String')
            string_item.graphic.changed.connect(self._dirty_run)

        string_item.data_type = rigs.AttrType.STRING

        self.add_out_socket('out_string', [], rigs.AttrType.STRING)

    def _implement_run(self, socket=None):
        socket = self.get_socket('out_string')
        socket.value = self.get_socket('string').value

        update_socket_value(socket, eval_targets=self._signal_eval_targets)


class JointsItem(NodeItem):
    item_type = ItemType.JOINTS
    item_name = 'Get Joints'
    path = 'Structure'

    def _build_items(self):

        line_edit = self.add_string('joint filter')
        line_edit.data_type = rigs.AttrType.STRING

        exclude_line_edit = self.add_string('joint exclude')
        exclude_line_edit.data_type = rigs.AttrType.STRING

        if self.graphic:
            line_edit.graphic.set_placeholder('Joint Search')
            line_edit.graphic.changed.connect(self._dirty_run)

            exclude_line_edit.graphic.set_placeholder('Joint Exclude Search')
            exclude_line_edit.graphic.changed.connect(self._dirty_run)

        self.add_out_socket('joints', [], rigs.AttrType.TRANSFORM)

        self._joint_entry_widget = line_edit

    def _get_joints(self):
        filter_text = self.get_socket_value('joint filter')
        exclude_text = self.get_socket_value('joint exclude')
        joints = util_ramen.get_joints(filter_text[0], exclude_text[0])
        return joints

    def _implement_run(self, socket=None):

        joints = self._get_joints()
        if joints is None:
            joints = []

        util.show('\tJoints Found: %s' % joints)
        socket = self.get_socket('joints')
        socket.value = joints
        update_socket_value(socket, eval_targets=self._signal_eval_targets)


class FootRollJointsItem(JointsItem):
    item_type = ItemType.FOOTROLL_JOINTS
    item_name = 'Get Foot Roll Joints'
    path = 'Structure'

    def _build_items(self):
        if self.graphic:
            self._current_socket_pos = 10

        ankle = self.add_string('ankle')
        ankle.data_type = rigs.AttrType.STRING

        ball = self.add_string('ball')
        ball.data_type = rigs.AttrType.STRING

        toe = self.add_string('toe')
        toe.data_type = rigs.AttrType.STRING

        if self.graphic:

            ankle.graphic.changed.connect(self._dirty_run)
            ball.graphic.changed.connect(self._dirty_run)
            toe.graphic.changed.connect(self._dirty_run)

        self.add_out_socket('joints', [], rigs.AttrType.TRANSFORM)

    def _get_joints(self):
        hip = self.get_socket_value('ankle')
        knee = self.get_socket_value('ball')
        ankle = self.get_socket_value('toe')

        joints_string = '%s,%s,%s' % (hip[0], knee[0], ankle[0])

        joints = util_ramen.get_joints(joints_string)
        return joints


class JointsItemQuadruped(JointsItem):

    item_type = ItemType.QUADRUPED_JOINTS
    item_name = 'Get Quad Leg Joints'
    path = 'Structure'

    def _build_items(self):

        if self.graphic:
            self.graphic._current_socket_pos = 10
        hip = self.add_string('hip')
        hip.data_type = rigs.AttrType.STRING

        knee = self.add_string('knee')
        knee.data_type = rigs.AttrType.STRING

        ankle = self.add_string('ankle')
        ankle.data_type = rigs.AttrType.STRING

        foot = self.add_string('foot')
        foot.data_type = rigs.AttrType.STRING

        if self.graphic:

            hip.graphic.changed.connect(self._dirty_run)
            knee.graphic.changed.connect(self._dirty_run)
            ankle.graphic.changed.connect(self._dirty_run)
            foot.graphic.changed.connect(self._dirty_run)

        self.add_out_socket('joints', [], rigs.AttrType.TRANSFORM)

    def _get_joints(self):
        hip = self.get_socket_value('hip')
        knee = self.get_socket_value('knee')
        ankle = self.get_socket_value('ankle')
        foot = self.get_socket_value('foot')

        joints_string = '%s,%s,%s,%s' % (hip[0], knee[0], ankle[0], foot[0])

        joints = util_ramen.get_joints(joints_string)
        return joints


class ImportDataItem(NodeItem):
    item_type = ItemType.DATA
    item_name = 'Import Data'
    path = 'Data'

    def _build_items(self):

        self.add_in_socket('Eval IN', [], rigs.AttrType.EVALUATION)
        line_edit = self.add_string('data name')

        line_edit.data_type = rigs.AttrType.STRING

        self.add_bool('Clear Current Data')

        self.add_out_socket('result', [], rigs.AttrType.STRING)
        self.add_out_socket('Eval OUT', [], rigs.AttrType.EVALUATION)

        self._data_entry_widget = line_edit

        if line_edit.graphic:
            line_edit.graphic.set_placeholder('Data Name')
            line_edit.graphic.changed.connect(self._dirty_run)

    def _implement_run(self, socket=None):

        data_name = self._data_entry_widget.value[0]

        new_scene_widget = self._sockets['Clear Current Data']
        if new_scene_widget.value:
            if in_maya:
                cmds.file(new=True, f=True)
            # if in_unreal:
            #    unreal_lib.graph.reset_current_control_rig()
            if in_houdini:
                houdini_lib.core.clear()

        process_inst = process.get_current_process_instance()

        process_inst.import_data(data_name, sub_folder=None)


class PrintItem(NodeItem):
    item_type = ItemType.PRINT
    item_name = 'Print'
    path = 'Utility'

    def _build_items(self):
        self.add_in_socket('input', [], rigs.AttrType.ANY)

    def _implement_run(self, socket=None):

        socket = self.get_socket('input')
        util.show('Ramen Print: %s' % socket.value)


class RigItem(NodeItem):
    item_type = ItemType.RIG
    path = 'Rig'

    def __init__(self, name='', uuid_value=None):

        self._temp_parents = {}
        super(RigItem, self).__init__(name, uuid_value)

        self.rig_state = None
        self.layer = 0

    def _init_node_width(self):
        return 180

    def _init_uuid(self, uuid_value):
        super(RigItem, self)._init_uuid(uuid_value)
        self.rig.uuid = self.uuid

    def _init_rig_class_instance(self):
        return rigs.Rig()

    def _build_items(self):

        if self.graphic:
            self.graphic._current_socket_pos = 20

        if not self.rig:
            return

        attribute_names = self.rig.get_all_attributes()
        ins = self.rig.get_ins()
        outs = self.rig.get_outs()
        items = self.rig.get_node_attributes()

        self._dependency.update(self.rig.get_attr_dependency())

        for attr_name in attribute_names:

            if attr_name in items:

                value, attr_type = self.rig.get_node_attribute(attr_name)
                widget = None

                if attr_type == rigs.AttrType.TITLE:
                    title = self.add_title(attr_name)
                    title.data_type = attr_type

                if attr_type == rigs.AttrType.STRING:
                    widget = self.add_string(attr_name)

                if attr_type == rigs.AttrType.BOOL:
                    widget = self.add_bool(attr_name)

                if attr_type == rigs.AttrType.INT:
                    widget = self.add_int(attr_name)

                if attr_type == rigs.AttrType.NUMBER:
                    widget = self.add_number(attr_name)

                if attr_type == rigs.AttrType.VECTOR:
                    widget = self.add_vector(attr_name)

                if widget:
                    widget.data_type = attr_type
                    widget.value = value

                    if widget.graphic:
                        widget.graphic.changed.connect(self._dirty_run)

            if attr_name in ins:
                value, attr_type = self.rig.get_in(attr_name)

                if attr_name == 'parent':
                    self.add_top_socket(attr_name, value, attr_type)
                else:
                    self.add_in_socket(attr_name, value, attr_type)

        for attr_name in outs:
            value, attr_type = self.rig.get_out(attr_name)
            self.add_out_socket(attr_name, value, attr_type)

    def _run(self, socket):

        sockets = self.get_all_sockets()
        for name in sockets:
            node_socket = sockets[name]

            value = node_socket.value

            if name == 'joints':
                self.layer = 0
                input_sockets = self.get_inputs('joints')
                if input_sockets:
                    lines = input_sockets[0].lines

                    for inc, line in enumerate(lines):
                        if line.target.parent == self:
                            self.layer = inc

                self.rig.set_layer(self.layer)

        if isinstance(socket, str):
            socket = sockets[socket]

        if socket:
            self.dirty = True
            self.rig.dirty = True
            update_socket_value(socket, update_rig=True)

            if not self.rig.is_built():
                self.load_rig()
                self.rig.create()
                self.rig.set_layer(self.layer)

        else:
            self.rig.create()

            self.rig.set_layer(self.layer)

            if in_unreal:
                return

            for name in self._out_sockets:
                out_socket = self._out_sockets[name]
                value = self.rig.attr.get(name)
                out_socket.value = value

    def _custom_run(self):
        # this is used when a rig doesn't have a rig_util. Meaning it doesn't require a custom node/set in the DCC package
        return

    @util_ramen.decorator_auto_compile_off
    @util_ramen.decorator_undo('Node Run')
    def _implement_run(self, socket=None):

        if not self.rig.has_rig_util():
            self._custom_run()

        self._run(socket)

        self.update_position()

        self._handle_platform_connections()

    def _handle_platform_connections(self):

        if in_maya:
            return

        if not self.rig.has_rig_util():
            return

        sockets = self.get_all_sockets()

        for socket_name in sockets:
            self._connect_platform_inputs(socket_name)
            self._connect_platform_outputs(socket_name)

    def _connect_platform_inputs(self, name):
        inputs = self.get_inputs(name)

        for in_socket in inputs:
            socket = self.get_socket(name)
            self._connect_platform(in_socket, socket)

    def _connect_platform_outputs(self, name):
        if name == 'Eval OUT':
            return
        outputs = self.get_outputs(name)

        for out_socket in outputs:
            socket = self.get_socket(name)
            self._connect_platform(socket, out_socket)

    def _connect_platform(self, source_socket, target_socket):

        node = source_socket.get_parent()

        if not is_rig(node):
            return

        name = source_socket.name
        if name == 'Eval IN' or name == 'Eval OUT':
            return

        in_node = target_socket.get_parent()
        in_name = target_socket.name

        if not node.rig.has_rig_util():
            util.warning('No source rig util')
            return

        if not in_node.rig.has_rig_util():
            util.warning('No target rig util')
            return

        rig = node.rig.rig_util
        in_rig = in_node.rig.rig_util

        if in_unreal:

            for rig_solve_key in rig.solve_dict:
                rig_solve = rig.solve_dict[rig_solve_key]
                in_rig_solve = in_rig.solve_dict[rig_solve_key]

                rig_node = rig_solve['node']
                in_rig_node = in_rig_solve['node']

                if rig.is_built() and in_rig.is_built():
                    unreal_lib.graph.add_link(rig_node, name, in_rig_node, in_name,
                                              rig_solve['controller'])

        if in_houdini:
            apex = houdini_lib.graph.current.apex
            apex_edit = houdini_lib.graph.current.apex_node

            source_port = apex.getPort(rig.sub_apex_node, name)

            if in_rig.sub_apex_node:
                target_port = apex.getPort(in_rig.sub_apex_node, in_name)
                apex.addWire(source_port, target_port)

            houdini_lib.graph.update_apex_graph(apex_edit, apex)

    def _disconnect_unreal(self):

        self.rig.rig_util.remove_connections()

    def update_position(self):

        if not self.graphic:
            return

        spacing = 1
        offset = 0
        scale_x = 1
        scale_y = 1
        position = [0, 0]

        if in_unreal:
            spacing = 2

        if in_houdini:
            spacing = .01
            scale_y = -1

        if self.rig.has_rig_util():
            self.rig.load()

        if not self.rig.is_valid():
            return

        if self.graphic:
            position = [self.graphic.pos().x(), self.graphic.pos().y()]
        else:
            position = self.orig_position

        self.rig.rig_util.set_node_position((position[0] - offset) * spacing * scale_x, (position[1] - offset) * spacing * scale_y)

    def run_inputs(self):
        self.load_rig()
        super(RigItem, self).run_inputs()

    @util_ramen.decorator_auto_compile_off
    @util_ramen.decorator_undo('Delete Rig Node')
    def delete(self):
        super(RigItem, self).delete()

        self.rig.delete()

    def store(self):
        item_dict = super(RigItem, self).store()

        item_dict['rig uuid'] = self.rig.uuid

        return item_dict

    def load(self, item_dict):
        super(RigItem, self).load(item_dict)

    def load_rig(self):
        if self.rig.is_valid():
            return

        self.rig.load()

        self.rig.uuid = self.uuid
        if in_maya:

            if self.rig.attr.exists('controls'):
                value = self.rig.attr.get('controls')
                if value:
                    self.dirty = False
                    self.rig.dirty = False

                    self.set_socket('controls', value, run=False)
            else:
                self.dirty = True
                self.rig.dirty = True


class GetTransform(RigItem):
    item_type = ItemType.GET_TRANSFORM
    item_name = 'Get Transform At Index'
    path = 'Data'

    def _custom_run(self, socket=None):
        data = self.get_socket('transforms').value

        data_at_index = []

        if data:
            index = self.get_socket_value('index')[0]
            try:
                data_at_index = [data[index]]
            except IndexError:
                util.warning('\tCould not get transform at index %s from data: %s' % (index, data))

        util.show('\tFound: %s' % data_at_index)
        socket = self.get_socket('transform')
        socket.value = data_at_index
        self.rig.attr.set('transform', data_at_index)

    def _init_rig_class_instance(self):
        return rigs_crossplatform.GetTransform()


class GetTransforms(RigItem):
    item_type = ItemType.GET_TRANSFORMS
    item_name = 'Get Transforms Multiple At Index'
    path = 'Data'

    def _custom_run(self, socket=None):
        pass

        data = []
        for inc in range(0, 5):
            current_inc = inc + 1
            sub_data = self.get_socket('transforms%s' % current_inc).value
            if sub_data:
                index = self.get_socket_value('index%s' % current_inc)[0]
                try:
                    data_at_index = sub_data[index]
                    data.append(data_at_index)
                except IndexError:
                    util.warning('\tCould not get transform at index %s from data: %s' % (index, sub_data))

        util.show('\tFound: %s' % data)
        socket = self.get_socket('transforms')
        socket.value = data
        self.rig.attr.set('transforms', data)

    def _init_rig_class_instance(self):
        return rigs_crossplatform.GetTransforms()


class GetSubControls(RigItem):
    item_type = ItemType.GET_SUB_CONTROLS
    item_name = 'Get Sub Controls'
    path = 'Data'

    def _custom_run(self, socket=None):

        controls = self.get_socket('controls').value

        if controls:
            control_index = self.get_socket_value('control_index')[0]
            if control_index > len(controls) - 1:
                sub_controls = None
                util.warning('\tCould not find sub controls. No control at index %s. Controls: %s' % (control_index, controls))
            else:
                sub_controls = util_ramen.get_sub_controls(controls[control_index])
        else:
            util.warning('\tCould not find sub controls. No controls')
            sub_controls = None

        util.show('\tSub Control Found: %s' % sub_controls)
        socket = self.get_socket('sub_controls')
        socket.value = sub_controls
        self.rig.attr.set('sub_controls', sub_controls)

    def _init_rig_class_instance(self):
        return rigs_crossplatform.GetSubControls()


class ParentItem(RigItem):
    item_type = ItemType.PARENT
    item_name = 'Parent'
    path = 'Rig'

    def __init__(self, name='', uuid_value=None):
        super(ParentItem, self).__init__(name, uuid_value)
        self._last_data = []

    def _revert_parenting(self):

        for data in self._last_data:
            child = data[0]
            parent = data[1]

            child_names = cmds.ls(child, uuid=True)
            parent_name = cmds.ls(parent, uuid=True)

            if parent:
                if child_names and parent_name:
                    cmds.parent(child_names, parent_name)
            else:
                if child_names:
                    cmds.parent(child_names, w=True)

        self._last_data = []

    def _store_parenting(self, children):
        new_children = []

        for child in children:

            space_xform = space.get_xform_group(child, 'space')
            if space_xform:
                child = space_xform

            parent = cmds.listRelatives(child, p=True, f=True)
            if parent:
                parent = parent[0]
            else:
                parent = None

            self._last_data.append([cmds.ls(child, uuid=True), cmds.ls(parent, uuid=True)])

            new_children.append(child)

        return new_children

    def _handle_parenting(self, parent, children):

        for data in self._last_data:
            parent = data[0]
            child = data[1]

        if not self._last_data:
            children = self._store_parenting(children)

        try:
            cmds.parent(children, parent)
        except:
            util.warning('Could not parent %s under %s' % (children, parent))

        for child in children:

            space_xform = space.get_xform_group(child, 'space')
            if space_xform:
                child = space_xform

            space.zero_out(child)

    def _custom_run(self, socket=None):
        if in_unreal or in_houdini:
            return

        if self._last_data:
            self._revert_parenting()

        parent_socket = self.get_socket('parent')
        parent = parent_socket.value

        parent_index_socket = self.get_socket('parent_index')
        parent_index = parent_index_socket.value
        if parent_index != []:
            parent_index = parent_index[0]

        if parent:
            if parent_index > len(parent) - 1:
                util.warning('Could not get parent at index')
                return
            parent = parent[parent_index]
        else:
            return

        children_socket = self.get_socket('children')
        children = children_socket.value

        if not children:
            return

        all_children = self.get_socket('affect_all_children').value
        child_index = self.get_socket('child_indices').value

        if not all_children:
            if child_index != []:
                child_index = str(child_index[0])

            indices = list(map(int, re.split(r'[,\s]+', child_index.strip())))

            children = [children[i] if -len(children) <= i < len(children) else None for i in indices]

        self._handle_parenting(parent, children)

        util.show('Parent: %s Children: %s' % (parent, children))

    def _init_rig_class_instance(self):
        return rigs_crossplatform.Parent()


class AnchorItem(RigItem):
    item_type = ItemType.ANCHOR
    item_name = 'Anchor'
    path = 'Rig'

    def _init_rig_class_instance(self):
        return rigs_crossplatform.Anchor()


class SwitchItem(RigItem):
    item_type = ItemType.SWITCH
    item_name = 'Switch'
    path = 'Rig'

    def _init_rig_class_instance(self):
        return rigs_crossplatform.Switch()


class SpaceSwitchItem(RigItem):
    item_type = ItemType.SPACE_SWITCH
    item_name = 'Space Switch'
    path = 'Rig'

    def _init_rig_class_instance(self):
        return rigs_crossplatform.SpaceSwitch()


class FkItem(RigItem):
    item_type = ItemType.FKRIG
    item_name = 'Fk Rig'

    def _init_color(self):
        return [80, 80, 80, 255]

    def _init_rig_class_instance(self):
        return rigs_crossplatform.Fk()


class IkItem(RigItem):
    item_type = ItemType.IKRIG
    item_name = 'Ik Rig'

    def _init_color(self):
        return [80, 80, 80, 255]

    def _init_rig_class_instance(self):
        return rigs_crossplatform.Ik()


class IkQuadrupedItem(RigItem):
    item_type = ItemType.IKRIG_QUADRUPED
    item_name = 'Ik Quadruped Rig'

    def _init_color(self):
        return [80, 80, 80, 255]

    def _init_rig_class_instance(self):
        return rigs_crossplatform.IkQuadruped()


class FootRollItem(RigItem):
    item_type = ItemType.FOOTROLL_RIG
    item_name = 'FootRoll Rig'

    def _init_color(self):
        return [80, 80, 80, 255]

    def _init_rig_class_instance(self):
        return rigs_crossplatform.FootRoll()


class SplineIkItem(RigItem):
    item_type = ItemType.SPLINEIKRIG
    item_name = 'IK Spline Rig'

    def _init_color(self):
        return [80, 80, 80, 255]

    def _init_rig_class_instance(self):
        return rigs_crossplatform.SplineIk()


class WheelItem(RigItem):
    item_type = ItemType.WHEELRIG
    item_name = 'Wheel Rig'

    def _init_color(self):
        return [80, 80, 80, 255]

    def _init_rig_class_instance(self):
        return rigs_crossplatform.Wheel()


class BendyItem(RigItem):
    item_type = ItemType.BENDYRIG
    item_name = 'Bendy Rig'

    def _init_color(self):
        return [80, 80, 80, 255]

    def _init_rig_class_instance(self):
        return rigs_crossplatform.Bendy()


class AimMultiAtCurve(RigItem):
    item_type = ItemType.AIM_MULTI_AT_CURVE
    item_name = 'Aim Multi At Curve'

    def _init_color(self):
        return [80, 80, 80, 255]

    def _init_rig_class_instance(self):
        return rigs_crossplatform.AimMultiAtCurve()

#--- registry


register_item = {
    BundleItem.item_type: BundleItem,
    RerouteItem.item_type: RerouteItem,
    InputItem.item_type: InputItem,
    OutputItem.item_type: OutputItem,
    FkItem.item_type: FkItem,
    IkItem.item_type: IkItem,
    SplineIkItem.item_type: SplineIkItem,
    IkQuadrupedItem.item_type: IkQuadrupedItem,
    FootRollItem.item_type: FootRollItem,
    WheelItem.item_type: WheelItem,
    BendyItem.item_type: BendyItem,
    AimMultiAtCurve.item_type: AimMultiAtCurve,
    JointsItem.item_type: JointsItem,
    FootRollJointsItem.item_type: FootRollJointsItem,
    JointsItemQuadruped.item_type: JointsItemQuadruped,
    ImportDataItem.item_type: ImportDataItem,
    CurveShapeItem.item_type: CurveShapeItem,
    UniformCurveShapeItem.item_type: UniformCurveShapeItem,
    ColorItem.item_type: ColorItem,
    PrintItem.item_type: PrintItem,
    StringNode.item_type: StringNode,
    GetSubControls.item_type: GetSubControls,
    GetTransform.item_type: GetTransform,
    GetTransforms.item_type: GetTransforms,
    ParentItem.item_type: ParentItem,
    AnchorItem.item_type: AnchorItem,
    SwitchItem.item_type: SwitchItem,
    SpaceSwitchItem.item_type: SpaceSwitchItem,
    TransformVectorItem.item_type: TransformVectorItem,
    PlatformVectorItem.item_type:PlatformVectorItem,

}


def get_all_nodes(node):
    view = node.graphic.scene().view
    return view.items


@util_ramen.decorator_auto_compile_off
@util_ramen.decorator_undo('Update Socket')
def update_socket_value(socket, update_rig=False, eval_targets=False):

    source_node = socket.get_parent()
    uuid = source_node.uuid

    has_lines = False
    if hasattr(socket, 'lines'):
        if socket.lines:
            has_lines = True

    if has_lines:
        if socket.lines[0].target == socket:
            socket = socket.lines[0].source
            log.info('update source as socket %s' % socket.name)

    value = socket.value

    if not auto_update:
        return

    if update_rig:
        source_node.rig.set_attr(socket.name, value)

    if in_unreal:
        outputs = source_node.get_outputs(socket.name)
        target_nodes = []
        for output in outputs:

            target_node = output.get_parent()
            if target_node not in target_nodes:
                target_nodes.append(target_node)
            target_node.set_socket(output.name, value, run=False)


@util_ramen.decorator_auto_compile_off
@util_ramen.decorator_undo('Connect Socket')
def connect_socket(source_socket, target_socket, run_target=True):
    source_node = source_socket.get_parent()
    target_node = target_socket.get_parent()

    util.show('Connect socket %s.%s into %s.%s' % (source_node.name,
                                                   source_socket.name, target_node.name, target_socket.name))

    widget = target_node.get_widget(target_socket.name)
    if widget:
        widget.set_title_only(True)

    if in_unreal:

        if is_rig(source_node):
            run_target = False

        if auto_update:
            if is_rig(source_node) and is_rig(target_node):
                if source_socket._data_type == rigs.AttrType.TRANSFORM and target_socket._data_type == rigs.AttrType.TRANSFORM:
                    if not target_node.rig.rig_util.is_built():
                        target_node.rig.rig_util.load()
                        target_node.rig.rig_util.build()
                    if not source_node.rig.rig_util.is_built():
                        source_node.rig.rig_util.load()
                        source_node.rig.rig_util.build()

                    if source_node.rig.rig_util.is_built():
                        for source_key in source_node.rig.rig_util.solve_dict:
                            source_solve = source_node.rig.rig_util.solve_dict[source_key]
                            target_solve = target_node.rig.rig_util.solve_dict[source_key]

                            controller = source_solve['controller']
                            source_unreal_node = source_solve['node']
                            target_unreal_node = target_solve['node']
                            unreal_lib.graph.add_link(source_unreal_node, source_socket.name,
                                                      target_unreal_node, target_socket.name,
                                                     controller)

                nodes = get_all_nodes(source_node)

                nodes = get_node_eval_order(nodes)
                handle_unreal_evaluation(nodes)

    if in_houdini:
        if is_rig(source_node) and is_rig(target_node):

            run_target = False

            if auto_update:
                apex = houdini_lib.graph.current.apex
                apex_edit = houdini_lib.graph.current.apex_node

                source_port = apex.getPort(source_node.rig.rig_util.sub_apex_node, source_socket.name)
                target_port = apex.getPort(target_node.rig.rig_util.sub_apex_node, target_socket.name)
                apex.addWire(source_port, target_port)

                houdini_lib.graph.update_apex_graph(apex_edit, apex)

    else:
        target_node.dirty = True

    if auto_update:
        if source_node.dirty:
            source_node.run(source_socket.name)

    value = source_socket.value

    if not auto_update:
        run_target = False

    target_node.set_socket(target_socket.name, value, run=run_target)


@util_ramen.decorator_auto_compile_off
@util_ramen.decorator_undo('Connect Socket')
def disconnect_socket(source_socket, target_socket, run_target=True):

    if not auto_update:
        return

    # TODO break apart into smaller functions
    node = target_socket.get_parent()
    util.show('Disconnect socket %s.%s %s' % (node.name, target_socket.name, node.uuid))

    widget = node.get_widget(target_socket.name)
    if widget:
        widget.set_title_only(False)
    """
    node = target_socket.get_parent()

    current_input = node.get_inputs(target_socket.name)

    if not current_input:
        return

    source_socket = current_input[0]
    source_node = None
    """
    source_node = None

    log.info('Remove socket value: %s %s' % (target_socket.name, node.name))

    if target_socket.name == 'joints' and not target_socket.value:
        out_nodes = node.get_output_connected_nodes()

        for out_node in out_nodes:
            if hasattr(out_node, 'rig'):
                out_node.rig.parent = []

    if in_unreal:
        run_target = False

        source_node = source_socket.get_parent()
        target_node = target_socket.get_parent()

        if is_rig(source_node) and is_rig(target_node):
            if target_socket._data_type == rigs.AttrType.TRANSFORM:

                source_node_unreal = source_node.rig.rig_util
                target_node_unreal = target_node.rig.rig_util

                if not target_node_unreal.is_built():
                    target_node_unreal.load()
                    target_node_unreal.build()

                if not source_node_unreal.is_built():
                    source_node_unreal.load()
                    source_node_unreal.build()

                for source_key in source_node_unreal.solve_dict:
                    source_solve = source_node_unreal.solve_dict[source_key]
                    target_solve = target_node_unreal.solve_dict[source_key]

                    controller = source_solve['controller']
                    source_node = unreal_lib.graph.n(source_solve['node'])
                    target_node = unreal_lib.graph.n(target_solve['node'])
                    try:
                        controller.break_link('%s.%s' % (source_node,
                                                         source_socket.name),
                                              '%s.%s' % (target_node,
                                                         target_socket.name),
                                              False)
                    except:
                        pass

                target_node = target_socket.get_parent()

                nodes = get_all_nodes(target_node)
                nodes = get_node_eval_order(nodes)
                handle_unreal_evaluation(nodes)

    target_socket.lines = []

    if in_houdini:

        if is_rig(source_node) and is_rig(target_node):

            run_target = False

            apex = houdini_lib.graph.current.apex
            apex_edit = houdini_lib.graph.current.apex_node

            source_port = apex.getPort(source_node.rig.rig_util.sub_apex_node, source_socket.name)
            target_port = apex.getPort(target_node.rig.rig_util.sub_apex_node, target_socket.name)

            apex.removeWire(source_port, target_port)
            houdini_lib.graph.update_apex_graph(apex_edit, apex)

    if target_socket.data_type == rigs.AttrType.TRANSFORM:
        target_node = target_socket.get_parent()
        target_node.rig.attr.set(target_socket.name, None)
        if source_node:
            if not is_rig(source_node):
                run_target = True

    node.set_socket(target_socket.name, None, run=run_target)


def test_pass_connection(line, source_socket, target_socket):

    connection_fail = False
    target_socket_type = None
    if target_socket:

        if hasattr(target_socket, 'socket_type'):
            target_socket_type = target_socket.socket_type

        if not hasattr(target_socket, 'data_type'):
            connection_fail = 'No type found'
        elif target_socket == source_socket:
            connection_fail = 'Same node'
        elif source_socket.data_type != target_socket.data_type:
            if source_socket.socket_type == SocketType.IN and not source_socket.data_type == rigs.AttrType.ANY:
                connection_fail = 'Different Type'

            if hasattr(target_socket, 'socket_type'):
                if target_socket.socket_type == SocketType.IN and not target_socket.data_type == rigs.AttrType.ANY:
                    connection_fail = 'Different Type'

            source_parent = source_socket.parent
            if source_parent.item_type == ItemType.REROUTE:
                connection_fail = False
    else:
        connection_fail = 'No target for line'

    if connection_fail:
        source_socket.remove_line(line)
        line = None
        util.warning('Cannot connect sockets: %s' % connection_fail)
        return line

    if not target_socket:
        source_socket.remove_line(line)
        line = None
        return line

    socket_type = source_socket.socket_type

    if target_socket == line or not target_socket_type:
        source_socket.remove_line(line)
        return line
    if socket_type == target_socket_type:
        source_socket.remove_line(line)
        return line

    if socket_type == SocketType.OUT and target_socket_type == SocketType.IN:
        line.source = source_socket
        line.target = target_socket
        line.graphic.point_b = target_socket.graphic.get_center()

    elif socket_type == SocketType.OUT and target_socket_type == SocketType.TOP:
        line.source = source_socket
        line.target = target_socket
        line.graphic.point_b = target_socket.graphic.get_center()

    elif socket_type == SocketType.TOP and target_socket_type == SocketType.OUT:
        line.source = target_socket
        line.target = source_socket
        line.graphic.point_a = target_socket.graphic.get_center()

    elif socket_type == SocketType.IN and target_socket_type == SocketType.OUT:
        line.source = target_socket
        line.target = source_socket
        line.graphic.point_a = target_socket.graphic.get_center()

    return line


def is_registered(node):

    if hasattr(node, 'item_type'):
        if node.item_type in register_item:
            return True
    if not hasattr(node, 'base'):
        return False
    if node.base.item_type in register_item:
        return True

    return False


def is_rig(node):
    if issubclass(node.__class__, RigItem):
        return True
    return False


def is_input_node(node):
    if hasattr(node, 'base'):
        node = node.base
    if issubclass(node.__class__, InputItem):
        return True
    return False


def is_output_node(node):
    if hasattr(node, 'base'):
        node = node.base

    if issubclass(node.__class__, OutputItem):
        return True
    return False


def get_base(nodes):
    nodes = [node.base for node in nodes if hasattr(node, 'base')]

    return nodes


def filter_nonregistered(nodes):
    found = list(filter(is_registered, nodes))

    return found


def filter_rigs(nodes):
    found = list(filter(is_rig, nodes))
    return found


def filter_remove_input_output(nodes):
    found = [node for node in nodes if not is_input_node(node) and not is_output_node(node)]

    return found


def remove_unreal_evaluation(nodes):

    nodes = filter_nonregistered(nodes)
    for node in nodes:
        if not node.rig.has_rig_util():
            continue
        node.rig.load()
        if not node.rig.state == rigs.RigState.CREATED:
            continue

        for controller in node.rig.rig_util.get_controllers():
            node_name = node.rig.rig_util.name()
            try:
                controller.break_all_links('%s.ExecuteContext' % node_name, True, False)
                controller.break_all_links('%s.ExecuteContext' % node_name, False, False)
            except:
                util.warning('Unable to deal with Execute Context')


def remove_unreal_connections(nodes):
    for node in nodes:

        if not node.rig.has_rig_util():
            node.rig.rig_util.remove_connections()


def add_unreal_evaluation(nodes):

    nodes = filter_nonregistered(nodes)

    remove_unreal_evaluation(nodes)

    last_nodes = [None, None, None]

    with unreal.ScopedSlowTask(len(nodes), "Build Ramen eval...") as slow_task:
        slow_task.make_dialog(can_cancel=True)

        for node in nodes:
            name = node.name
            slow_task.enter_progress_frame(work=1.0, desc=f"Building eval {name}")
            nodes = [None, None, None]
            if node.rig.has_rig_util():
                if not node.rig.rig_util.is_built():
                    node.rig.load()
                    if not node.rig.state == rigs.RigState.CREATED:
                        node.rig.create()
                    if not node.rig.state == rigs.RigState.CREATED:
                        continue
                controllers = node.rig.rig_util.get_controllers()
                start_nodes = node.rig.rig_util.get_graph_start_nodes()
                nodes = node.rig.rig_util.get_nodes()

                node.update_position()
            else:
                continue

            for controller, start_node, node, last_node in zip(controllers, start_nodes, nodes, last_nodes):

                source_node = last_node
                if not last_node:
                    source_node = start_node

                unreal_lib.graph.add_link(source_node, 'ExecuteContext', node, 'ExecuteContext', controller)

            last_nodes = nodes

            if slow_task.should_cancel():
                unreal.log_warning("Build Ramen Eval cancelled.")
                break


def get_node_eval_order(nodes):
    nodes = filter_nonregistered(nodes)

    start_tip_nodes = []
    start_nodes = []

    mid_nodes = []
    end_nodes = []
    disconnected_nodes = []
    sub_nodes = []

    for node in nodes:
        if node.rig.has_rig_util():
            node.rig.load()

        inputs = node.get_input_connected_nodes()
        outputs = node.get_output_connected_nodes()

        if hasattr(node, 'bundle'):
            sub_nodes.append(node)
            continue

        if not inputs and not outputs:
            disconnected_nodes.append(node)
            continue
        if inputs and outputs:
            mid_nodes.append(node)
            continue
        if not inputs:
            has_ancestor_input = False
            for output_node in outputs:
                sub_inputs = output_node.get_input_connected_nodes()
                if sub_inputs:
                    has_ancestor_input = True
                    break
            if has_ancestor_input:
                start_nodes.append(node)
            else:
                start_tip_nodes.append(node)
        if not outputs:
            input_nodes = node.get_input_connected_nodes()
            if not input_nodes:
                disconnected_nodes.append(node)
            else:
                end_nodes.append(node)

    nodes_in_order = []
    nodes_in_order += disconnected_nodes

    pre_order_nodes = []

    connected_nodes = start_tip_nodes + start_nodes + mid_nodes + end_nodes

    no_sub_nodes = connected_nodes
    connected_nodes += sub_nodes

    if connected_nodes:
        depth_nodes = get_start_nodes(no_sub_nodes, True)

        if depth_nodes:
            pre_order_nodes = pre_order(depth_nodes, connected_nodes)
        else:
            pre_order_nodes = pre_order(connected_nodes, connected_nodes)

    if pre_order_nodes:
        nodes_in_order += pre_order_nodes
    return nodes_in_order


def get_start_nodes(nodes, skip_bundle_nodes=False):
    start_nodes = []

    for node in nodes:

        if skip_bundle_nodes and hasattr(node, 'bundle'):
            continue

        inputs = node.get_input_connected_nodes()
        if inputs:
            continue

        outputs = node.get_output_connected_nodes()

        start = True
        for output in outputs:
            out_ins = output.get_input_connected_nodes()

            for out_in in out_ins:
                out_in_ins = out_in.get_input_connected_nodes()
                if out_in_ins:
                    start = False
                    break

            if not start:
                break

        if not start:
            continue

        start_nodes.append(node)

    eval_node = []
    not_eval_node = []

    for node in start_nodes:
        if node.has_out_socket('Eval OUT'):
            eval_node.append(node)
        else:
            not_eval_node.append(node)

    start_nodes = []
    if eval_node:
        start_nodes += eval_node
    if not_eval_node:
        start_nodes += not_eval_node

    return start_nodes


def get_nodes_at_depth(nodes, depth_dict=None):

    if not depth_dict:
        depth_dict = {}

    for node in nodes:

        inputs = node.get_input_connected_nodes()
        outputs = node.get_output_connected_nodes()

        if not depth_dict.get(node, None):
            depth_dict[node] = 1

        if outputs:

            for output_node in outputs:

                if not depth_dict.get(output_node, None):
                    depth_dict[output_node] = depth_dict[node] + 1

                if depth_dict[output_node] <= depth_dict[node]:
                    depth_dict[output_node] = depth_dict[node] + 1

        if inputs:
            depth_dict[node] += 1

            for input_node in inputs:

                if not depth_dict.get(input_node, None):
                    depth_dict[input_node] = 1

                if depth_dict[input_node] >= depth_dict[node]:
                    depth_dict[node] = depth_dict[input_node]
                    depth_dict[node] += 1

                in_outs = input_node.get_output_connected_nodes()

                shallow = 10000000

                for in_out_node in in_outs:
                    if not depth_dict.get(in_out_node, None):
                        depth_dict[in_out_node] = depth_dict[input_node] + 1

                    depth = depth_dict[in_out_node]

                    if depth < shallow:
                        shallow = depth

                if depth_dict[input_node] < shallow:
                    depth_dict[input_node] = shallow

                    for in_out_node in in_outs:
                        if depth_dict[in_out_node] <= shallow:
                            depth_dict[in_out_node] = shallow + 1

    sorted_keys_by_value = sorted(depth_dict, key=lambda k: depth_dict[k])
    return sorted_keys_by_value


@util_ramen.decorator_auto_compile_off
@util_ramen.decorator_undo('Handle Eval')
def handle_unreal_evaluation(nodes):
    if not in_unreal:
        return
    if not unreal_lib.graph.get_current_control_rig():
        return

    add_unreal_evaluation(nodes)


@util_ramen.decorator_auto_compile_off
@util_ramen.decorator_undo('Handle Bundle')
def handle_unreal_bundles(nodes):
    with unreal.ScopedSlowTask(len(nodes), "Build Ramen connections...") as slow_task:
        slow_task.make_dialog(can_cancel=True)

        for node in nodes:

            if type(node) == BundleItem:

                name = node.name
                description = node.description.value
                if not description:
                    description = ''
                slow_task.enter_progress_frame(work=1.0, desc=f"Building connections {name} {description}")

                node._fix_unreal_connections()

            if slow_task.should_cancel():
                unreal.log_warning("Build Ramen connections cancelled.")
                break

    with unreal.ScopedSlowTask(len(nodes), "Build Ramen bundles...") as slow_task:
        slow_task.make_dialog(can_cancel=True)

        for node in nodes:

            if type(node) == BundleItem:
                name = node.name
                description = node.description.value
                if not description:
                    description = ''
                slow_task.enter_progress_frame(work=1.0, desc=f"Building bundle {name} {description}")
                node._init_unreal_collapse_node()

            if slow_task.should_cancel():
                unreal.log_warning("Build Ramen bundles cancelled.")
                break


def post_order(end_nodes, filter_nodes):
    node_set = set(filter_nodes)
    results = []
    visited = set()

    def traverse(node):
        if node is None or node in visited:
            if node in node_set:
                results.remove(node)
            else:
                return
        visited.add(node)
        if node in node_set:
            results.append(node)
        parents = node.get_input_connected_nodes()

        for parent in parents:
            traverse(parent)

    for end_node in end_nodes:
        traverse(end_node)

    return results


def post_order_increment(end_nodes, count=100000):

    visited = set()

    parents = end_nodes
    results = []

    for inc in range(count):

        all_parents = parents
        parents = []

        for node in all_parents:
            if node in visited:
                continue

            results.append(node)

            node_parents = node.get_input_connected_nodes()

            parents += node_parents

            visited.add(node)

    return results


def pre_order(start_nodes, filter_nodes):

    node_set = set(filter_nodes)
    results = []
    visited = set()

    def traverse(node):

        if node is None or node in visited:
            return

        in_evals = get_input_depth(node, 'Eval IN')
        if in_evals:
            traverse(in_evals[0])

        parents = get_input_depth(node, 'parent')
        if parents:
            traverse(parents[-1])
        """
        sockets = node.get_inputs('joints')
        if sockets:
            for socket in sockets:
                if socket.lines:
                    for line in socket.lines:

                        source_node = line.source.get_parent()

                        add_node_to_order(source_node, results, node_set)

                        joint_outputs = source_node.get_outputs(line.source.name)

                        for joint_output in joint_outputs:
                            for line in joint_output.lines:
                                target_node = line.target.get_parent()
                                add_node_to_order(target_node, results, node_set)
        """
        all_ins = node.get_input_connected_nodes()
        for input_item in all_ins:
            traverse(input_item)

        add_node_to_order(node, results, node_set)
        visited.add(node)

        eval_outputs = node.get_output_connected_nodes('Eval OUT')
        for eval_out in eval_outputs:
            traverse(eval_out)

        if type(node) == BundleItem:

            input_node = node.input_node
            output_node = node.output_node

            sub_children = node.get_children_nodes()
            sub_children.remove(input_node)
            sub_children.remove(output_node)

            start_nodes = get_start_nodes(sub_children)

            traverse(input_node)

            for child in start_nodes:
                traverse(child)

            traverse(output_node)

        children = node.get_output_connected_nodes()
        if children:
            for child in children:
                traverse(child)

    for start_node in start_nodes:
        if not start_node in visited:
            traverse(start_node)

    return results


def add_node_to_order(node, results, node_set):
    if not node in node_set or node in results:
        return

    results.append(node)


def get_input_depth(node, input_name):
    inputs = node.get_input_connected_nodes(input_name)
    input_order = []

    while inputs:
        input_node = inputs[0]
        input_order.insert(0, input_node)
        inputs = input_node.get_input_connected_nodes('parent')

    return input_order


def pre_order_depth(start_nodes, filter_nodes):
    node_set = set(filter_nodes)
    results = []
    visited = set()

    depth_dict = {}

    def traverse(node, depth=0):
        if not depth_dict.get(node, None):
            depth_dict[node] = depth
        elif depth_dict[node] < depth:
            depth_dict[node] = depth

        eval_in = node.get_input_connected_nodes('Eval IN')
        for in_node in eval_in:
            if not depth_dict.get(in_node, None):
                depth_dict[in_node] = depth
            eval_outputs = in_node.get_output_connected_nodes('Eval OUT')
            for eval_out in eval_outputs:
                if not eval_out in visited:
                    visited.add(eval_out)
                    if node in node_set:
                        results.append(eval_out)
                        depth = depth_dict[in_node]
                        depth_dict[eval_out] = depth + 1

        joints = node.get_input_connected_nodes('joints')
        for joint in joints:
            if not depth_dict.get(joint, None):
                depth_dict[joint] = depth
            joint_outputs = joint.get_output_connected_nodes('joints')
            for joint_output in joint_outputs:
                if not joint_output in visited:
                    visited.add(joint_output)
                    if node in node_set:
                        results.append(joint_output)
                        depth = depth_dict[joint]
                        depth_dict[joint_output] = depth + 1

        parents = node.get_input_connected_nodes('parent')
        for parent in parents:
            if not depth_dict.get(parent):
                depth_dict[parent] = depth
            if not parent in visited:
                visited.add(parent)
                if node in node_set:
                    results.append(parent)
                    depth = depth_dict[parent]
                    depth_dict[node] += 1

        if node is None or node in visited:
            return
        visited.add(node)
        if node in node_set:
            results.append(node)

        children = node.get_output_connected_nodes()

        depth += 1

        if children:
            for child in children:
                traverse(child, depth)

    for start_node in start_nodes:
        traverse(start_node)

    results = get_nodes_at_depth(results, depth_dict)
    return results, depth_dict


def update_node_positions(nodes):

    nodes = filter_rigs(nodes)

    if not nodes:
        return

    for node in nodes:
        node.update_position()


@util_ramen.decorator_auto_compile_off
@util_ramen.decorator_undo('Transfer Values')
def transfer_values(source_item, target_item):

        widgets = source_item.get_widgets()

        for widget in widgets:
            attr_name = widget.name
            if attr_name == 'joints':
                continue
            current_value = widget.value

            target_item.set_socket(attr_name, current_value)
            target_item.rig.attr.set(attr_name, current_value)

