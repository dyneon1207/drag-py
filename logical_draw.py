# coding: utf-8

from math import sqrt
from typing import Sequence
from threading import Lock
from networkx import predecessor
from graph import Hierarchy, Subgraph, vertex_t, edge_t, INVALID_EDGE, INVALID_VERTEX
from graph.utils import vertex_map
from lpm import DoubleOutNeighboursIterator, Lpm


class Point:
    x: float
    y: float
    
    def __init__(self, x: float = 0.0, y: float = 0.0):
        self.x = x
        self.y = y


class DrawParam():
    width: float
    height: float
    from_pt: Point
    to_pt: Point
    base_pt: Point
    arc_ratio: float
    arc_ratio_coefficient: float


class Ge():
    def __init__(self):
        pass

    # 根据两点和弧率，计算半径（弧率有正负之分）
    def radius(self, start_pt: Point, end_pt: Point, arc_ratio: float):
        dx = end_pt.x - start_pt.x
        dy = end_pt.y - start_pt.y
        l = sqrt(dx * dx + dy * dy)
        return (arc_ratio * arc_ratio + 0.25) * l / (2 * arc_ratio)

    # 根据两点和半径，计算弧率（半径有正负之分）
	# 这里弧率不超过0.5
    def arc_ratio(self, start_pt: Point, end_pt: Point, r: float):
        dx = end_pt.x - start_pt.x
        dy = end_pt.y - start_pt.y
        l = sqrt(dx * dx + dy * dy)
        ar = abs(r / l) - sqrt(r * r / (l * l) - 0.25) # 弧率不超过0.5；另外的一个解=r/l+sqrt(r*r/(l*l)-0.25)

        # 未考虑r=0的情况
        if r < 0 :
            return -ar
        else:
            return ar
    
    # 根据两点、半径（有正负之分），计算出圆心的坐标
    def center(self, start_pt: Point, end_pt: Point, r: float):
        x1 = start_pt.x
        x2 = end_pt.x
        y1 = start_pt.y
        y2 = end_pt.y
        k = -1 * (x1 - x2) / (y1 - y2)
        xa = (x1 + x2) * 0.5
        ya = (y1 + y2) * 0.5
        s = r * r * 4 - (x1 - x2) * (x1 - x2) - (y1 - y2) * (y1 - y2)

        # 解方程组
        # yc=ya+k*(xc-xa)
        # (yc-ya)^2+(xc-xa)^2=s/4
        # A=k*k+1, B=2*(k*ya-k*xa-xa)
        # double C = (ya - xa) * (ya - xa) + xa * xa - s / 4
        if r > 0:
            # 这个公式有问题
            # http://topic.csdn.net/t/20020604/17/778025.html (10楼)
            # xc=(-B+sqrt(B*B-4*A*C))/(2*A)
            xc = xa + sqrt(s / (4 * (k * k + 1)))
        else:
            # 另外一个解(同上)
            # xc=(-B-sqrt(B*B-4*A*C))/(2*A);
            xc = xa - sqrt(s / (4 * (k * k + 1)))

			# 代入直线方程求yc
            yc = ya + k * (xc - xa)

			# 由于浮点数计算的问题，需要做一下处理
            if abs(xc) < 10e-3:
                xc = 0
            if abs(yc) < 10e-3:
                yc = 0
            return Point(xc, yc)

    # 根据两点和半径(从而确定圆弧所属的圆)，输入y坐标的时候计算x值
    def x_position(self, start_pt: Point, end_pt: Point, r: float, y: float):
        c = Point(self.center(start_pt, end_pt, r))
        t = sqrt(r * r - (y - c.y) * (y - c.y))
        if r > 0:
            x = c.x - t
        else:
            x = c.x + t
        return x

    def x_position_in_line(self, start_pt: Point, end_pt: Point, y: float):
        x1 = start_pt.x
        y1 = start_pt.y
        x2 = end_pt.x
        y2 = end_pt.y
        k = (y1 - y2) / (x1 - x2)
        return (y -y1) / k + x1


class MyVNGraph():
    vertex_position: dict[vertex_t, Point]
    radius: dict[edge_t, float]

    def __init__(self, g: Subgraph, dp: DrawParam):
        self.g = g
        self.dp = dp
        self.vertex_position = {}
        self.radius = {}
        self.init()
        self.init_from_to_pos()
    
    def init(self):
        for v in self.g.get_all_nodes():
            self.vertex_position[v] = Point(float('inf'), float('inf'))   
        for e in self.g.get_all_edges():
            self.radius[e] = float('inf')

    # 设置源点from和汇点to的坐标
    def init_from_to_pos(self):
        self.set_vertex_pos(self.g.get_source(), self.dp.from_pt)
        self.set_vertex_pos(self.g.get_target(), self.dp.to_pt)

    def get_vertex_pos(self, v: vertex_t):
        return self.vertex_position.get(v, Point())
    
    def get_edge_arc_radius(self, e: edge_t):
        return self.radius.get(e, 0.0)
    
    def set_vertex_pos(self, v: vertex_t, pt: Point):
        if v in self.vertex_position:
            self.vertex_position[v] = pt
        # 是否需要错误处理？
		# 这里只是简单的忽略掉，如果v不是有效的节点，则什么也不做
    
    def set_edge_arc_radius(self, e: edge_t, r: float):
        if e in self.radius:
            self.radius[e] = r
        # 错误处理同上


    """
	 * 寻找路径v->w，该路径的分支半径为r
	 * 前置条件：
	 *		1、确保path为空
	 *		2、v和w 不为空节点
	 *		3、radius不为DBL_MAX(表示该分支尚未绘制，分支半径不确定)
	"""
    def find_path(self, v: vertex_t, w: vertex_t, radius: float, path: Sequence[vertex_t]):
        u = w
        flag = False
        while u != v:
            for e in self.g.in_neighbours_edge(u):

                """
                * 不知道有没有问题？在我自己的测试中没有问题
                * 我的测试例子：
                *        double d=2.56;
                *        double f=2.56;
                *        cout<<(d==f)<<endl;
                *        f*=1.00;
                *        cout<<(d==f)<<endl;
                * 输出结果：都是1
                """
                if self.get_edge_arc_radius(e) == radius:
                    flag = True
                    path.insert(0, u)
                    u = self.g.get_edge_uv_tuple(e)[0]
                    break
            
            """
            *
			* 进行判断，如果flag为真，则表示找了符合条件的分支，则将flag置为false，为下一次迭代做准备
			*			   如果flag为假，则表示没有符合条件的分支，则清空path，并退出循环
			*
            """
            if flag:
                flag = False
            else:
                path.clear()
                break
        
        if path:
            path.insert(0, u)
    
    def is_vertex_set_pos(self, v: vertex_t):
        pt = self.get_vertex_pos(v)
        return pt.x != float('inf') and pt.y != float('inf')
    
    def is_edge_set_arc_radius(self, e: edge_t) -> bool:
        return self.get_edge_arc_radius(e) != float('inf')

    def get_radius_from_to(self, from_v: vertex_t, to_v: vertex_t) -> float:
        radius = 0.0
        for e in self.g.out_neighbours_edge(from_v):
            # 只要找到一个分支弧半径已设置的，就返回
            if (to_v == self.g.get_edge_uv_tuple(e)[0] and self.is_edge_set_arc_radius(e)):
                radius = self.get_edge_arc_radius(e)
                break
        return radius


class Predecessor():
    """
    前驱节点管理器
    用于管理有向无环图中节点的前驱关系
    """
    
    def __init__(self, g: Subgraph):
        """
        初始化前驱节点管理器
        
        Args:
            graph: 有向无环图实例
        """
        self.g = g
        self.predecessor = {}

    def __getitem__(self, v: vertex_t):
        """
        模拟 C++ 的 operator[] 行为：
        - 如果键存在，返回其值（在 Python 中返回对象或对象的引用/值）。
        - 如果键不存在，插入键并以 g.null_vertex() 作为默认值，然后返回该默认值。
        注意：这有副作用（可能修改 self.predecessor）。
        """

        if v not in self.predecessor:
            self.predecessor[v] = INVALID_VERTEX
        return self.predecessor[v]
    
    def __setitem__(self, v: vertex_t, pred: vertex_t):
        """
        设置节点的前驱节点
        
        Args:
            v: 目标节点
            pred: 前驱节点
        """
        self.predecessor[v] = pred

    def find_predecessor(self, v: vertex_t):
        """
        查找节点的前驱节点

        Args:
            v: 目标节点

        Returns:
            前驱节点，如果不存在则返回INVALID_VERTEX
        """
        return self.predecessor.get(v, INVALID_VERTEX)
    
    def set_predecessor(self, path: Sequence[vertex_t]):
        """
        设置路径中的前驱关系
        
        Args:
            path: 节点路径列表
        """
        if len(path) == 0:
            return
            
        # 使用反向选择器处理路径
        rvs = reversed(path)
        
        # 获取第一个节点
        v = next(rvs)
        w = INVALID_VERTEX
        
        for w in rvs:
            # TODO 有键进行赋值，无键也进行赋值
            # if(predecessor.find(v) != predecessor.end())
			# 	{
			# 		predecessor[v] = w;
			# 	}
			# 	else
			# 	{
			# 		predecessor.insert(map<Vertex, Vertex>::value_type(v, w));
			# 	}
            self.predecessor[v] = w
            v = w

    def __str__(self) -> str:
        """返回前驱关系的字符串表示"""
        return f"Predecessor map: {self.predecessor}"
            

class DrawParamUpdater():
    _is_draw_line_or_arc: bool       # 是否绘制直线或弧线
    _is_need_change_direction: bool  # 是否需要改变方向
    current_arc_ratio: float        # 当前弧率
    current_radius: float           # 当前半径
    count: int                      # 计数器，用于处理出现多个 “ 并联通路 ” 的情况

    def __init__(self, g: Subgraph, dp: DrawParam):
        self.current_source = INVALID_VERTEX
        self.current_target = INVALID_VERTEX
        self.current_from = g.get_source()
        self.current_to = g.get_target()
        self.dp = dp
        self.current_arc_ratio = dp.arc_ratio
        self._is_need_change_direction = True
        self.current_radius = Ge().radius(dp.from_pt, dp.to_pt, self.current_arc_ratio)
        print(f"Current radius: {self.current_radius}")

    # TODO vng
    def update_arc_ratio_with_count(self, v: vertex_t, w: vertex_t, vng: MyVNGraph):
        if self.count == 0:
            return
        elif self.count % 2 == 0:
            self.current_arc_ratio *= -1 * self.dp.arc_ratio_coefficient
            self.current_radius = Ge().radius(vng.get_vertex_pos(v), vng.get_vertex_pos(w), self.current_arc_ratio)
        else:
            self.current_arc_ratio *= -1
            self.current_radius *= -1

    # 目前的做法是将弧率还原，不过我想应该还有其它比较好的办法
    def reset_arc_ratio(self, v: vertex_t, w: vertex_t, vng: MyVNGraph):
        self.current_arc_ratio = self.dp.arc_ratio
        self.current_radius = Ge().radius(vng.get_vertex_pos(v), vng.get_vertex_pos(w), self.current_arc_ratio)

    def get_radius_from_to(self, v: vertex_t, w: vertex_t, pred: Predecessor, vng):
        return vng.get_radius_from_to(pred.find_predecessor(w), w)
    
    def update_arc_ratio(self, v: vertex_t, w: vertex_t, pred: Predecessor, vng):
        self.current_radius = -1 * self.get_radius_from_to(v, w, pred, vng)
        self.current_arc_ratio = Ge().arc_ratio(vng.get_vertex_pos(v), vng.get_vertex_pos(w), self.current_radius)

    def check_path_from_to(self, v: vertex_t, w: vertex_t, pred: Predecessor, vng, g: Subgraph) -> bool:
        u = pred.find_predecessor(w)
        if u == INVALID_VERTEX:
            return False
        has_find_path = True
        e = g.get_edge(u, w)
        if e != INVALID_VERTEX:
            path = vng.find_path(v, w, vng.get_edge_arc_radius(e), path)
            if len(path) == 0:
                has_find_path = False
        return has_find_path

    def update(self, v: vertex_t, w: vertex_t, pred: Predecessor, lpm: Lpm, vng: MyVNGraph, g: Subgraph):
        if v == self.current_source and w == self.current_target:
            self._is_draw_line_or_arc = self.set_parallel_path_arc_radius(v, w, lpm, vng)
        else:
            self._is_draw_line_or_arc = self.set_path_arc_radius(v, w, pred, lpm, vng, g)

    def set_path_arc_radius(self, v: vertex_t, w: vertex_t, pred: Predecessor, lpm: Lpm, vng, g: Subgraph):
        is_draw_line_or_arc = False # 绘制直线或弧线（默认是弧线）
        self.current_source = v
        self.current_target = w
        self.count = 0
        self.is_need_change_direction = False

        if not self.check_path_from_to(v, w, pred, vng, g):
            print(f"\n在源点：{v}, 汇点：{w}没有找到路径\n")
            # 表示源点from和汇点to是第一次开始绘制（这个时候应该特殊对待）
            if v == self.current_from and w == self.current_to:
                # 这种情况是总进风和总回风存在直线的情况
                if lpm.actualOutDegree(v) == 1 or lpm.actualInDegree(w) == 1:
                    is_draw_line_or_arc = True
            else:
                is_draw_line_or_arc = True
            self.reset_arc_ratio(v, w, vng)
        else:
            self.update_arc_ratio(v, w, pred, vng)
        return is_draw_line_or_arc
    
    def set_parallel_path_arc_radius(self, v: vertex_t, w: vertex_t, pred: Predecessor, lpm: Lpm, vng: MyVNGraph):
        is_draw_line_or_arc = False # 绘制直线或弧线（默认是弧线）
        self.update_arc_ratio_with_count(v, w, vng)
        if self.count != 0:
            self.is_need_change_direction = True
        if lpm.actualOutDegree(v) == 1 or lpm.actualInDegree(w) == 1:
            if self.count % 2 == 0 and self.count != 0:
                is_draw_line_or_arc = True
        return is_draw_line_or_arc

    def is_draw_line_or_arc(self) -> bool:
        return self._is_draw_line_or_arc
    
    def get_arc_radius(self):
        return self.current_radius

    def is_need_change_direction(self):
        return self._is_need_change_direction

    def set_current_from_to(self, v: vertex_t, w: vertex_t):
        self.current_from = v
        self.current_to = w

    def get_current_from(self):
        return self.current_from

    def get_current_to(self):
        return self.current_to

    def increaseCount(self):
        self.count += 1


class PathHelper():
    def __init__(self, path: Sequence[vertex_t]):
        self._path = path

    def get_at(self, pos: int):
        if not 0 <= pos < len(self._path):
            raise IndexError("位置索引超出范围")
        return self._path[pos]
    
    def reverse_get_at(self, pos: int):
        if not 0 <= pos < len(self._path):
            raise IndexError("位置索引超出范围")
        return self._path[-(pos + 1)]
    
    def remove(self, pos1: int, pos2: int):
        if not (0 <= pos1 < len(self._path)):
            raise IndexError("pos1 out of range")
        if not (0 <= pos2 < len(self._path)):
            raise IndexError("pos2 out of range")  
        del self._path[pos1 + 1:len(self._path) - pos2 - 1]

    # TODO comp传入函数，type
    def search(self, comp):
        # 正向查找newFrom
        pos = -1
        for i, item in enumerate(self._path):
            if comp(item):
                pos = i
                print(f"\n顺序找到: {item}")
                return pos
        return pos
    
    def reverse_search(self, comp):
        # 反向查找newTo
        pos = -1 # 确定newTo的位置，为下面的坐标计算做准备
        for i, item in enumerate(reversed(self._path)):
            if comp(item):
                pos = i
                print(f"\n逆序找到: {item}")
                return pos
        return pos
    

# TODO DummyEdgesRecorder的实现，存在问题
class DummyEdgesRecorder():
    _instance = None
    _lock = Lock()
    _dummy_edges: dict[edge_t, edge_t]
    
    def __new__(cls):
        """实现单例模式"""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if not hasattr(self, '_initialized'):
            self._dummy_edges = {}
            self._g = None
            self._initialized = True

    def attach_graph(self, g: Subgraph):
        if self._g is not g:
            self.clear_dummy_edges()
            self._g = g

    # 加入辅助分支到记录器中
    def add_dummy_edge(self, e: edge_t, ve: edge_t) -> None:
        if e and ve:
            self._dummy_edges[e] = ve

    # 是否辅助分支？
    def is_dummy_edge(self, e: edge_t):
        return e in self._dummy_edges

    def __getitem__(self, edge: edge_t):
        if not edge or not self._g:
            return self._g.null_edge() if self._g else None
            
        return self._dummy_edges.get(edge, self._g.null_edge())
    
    def clear_dummy_edges(self):
        if not self._dummy_edges or not self._g:
            return
        for dummy_edge in self._dummy_edges:
            self._g.remove_edge(dummy_edge)
        self._dummy_edges.clear()

    def __del__(self):
        """析构时清理资源"""
        self.clear_dummy_edges()


class ParallelEdgesCaculator():
    arc_ratio: float
    arc_ratio_coefficient: float

    def __init__(self, g: Subgraph, vng: MyVNGraph, arc_ratio: float, arc_ratio_coefficient: float):
        self.g = g
        self.vng = vng
        self.arc_ratio = arc_ratio
        self.arc_ratio_coefficient = arc_ratio_coefficient

    def calculate(self, v: vertex_t, w: vertex_t):
        """
        * 分支e(v, w)是遍历v->w之间的分支的第1个
		* 因此radius是已经绘制的分支的radius
        """
        previous_radius = self.vng.get_radius_from_to(v, w)
        print(f"\n节点 {v}->{w} 已绘制的并联分支半径: {previous_radius}")

        """
        * 计算直线并联并联分支时采取了一个小的技巧
		* 当遍历到第一条并联直线分支时，计算该直线分支的“弧半径”（根据arc_ratio和节点坐标来计算）
        """
        if previous_radius == 0:
            previous_radius = self.caculate_parallel_line_edge(self.g.get_edge(v, w))
            print(f"\n直线并联分支调整后的半径：{previous_radius}")
        count = 0
        for e in self.g.out_neighbours_edge(v):
            if not self.vng.is_edge_set_arc_radius(e):
                count += 1
                radius = self.caculate_parallel_arc_edge(count, previous_radius, v, w)
                self.vng.set_edge_arc_radius(e, radius)
                print(f"\n分支: {e} 尚未计算....")
                print(f"\n计算出的半径：{radius}")
                previous_radius = radius

    def caculate_parallel_arc_edge(self, count: int, previous_radius: float, v: vertex_t, w: vertex_t):
        if count == 0:
            return previous_radius
        current_arc_ratio = Ge().arc_ratio(self.vng.get_vertex_pos(v), self.vng.get_vertex_pos(w), previous_radius)
        if count % 2 == 0:
            current_arc_ratio *= -1 * self.arc_ratio_coefficient
            return Ge().radius(self.vng.get_vertex_pos(v), self.vng.get_vertex_pos(w), current_arc_ratio)
        else:
            return -1 * previous_radius
        
    def caculate_parallel_line_edge(self, e: edge_t):
        radius = Ge().radius(self.vng.get_vertex_pos(self.g.get_edge_uv_tuple(e)[0]), self.vng.get_vertex_pos(self.g.get_edge_uv_tuple(e)[1]), 
                        self.arc_ratio)
        self.vng.set_edge_arc_radius(e, radius)
        return radius

class LpmLogicalDraw():
    current_raidus: float # 当前半径

    def __init__(self, dp: DrawParam, predecessor: Predecessor, dpu: DrawParamUpdater):
        self.dp = dp
        self.predecessor = predecessor
        self.dpu = dpu
        
    def color_line_edge_path(self, path: Sequence[vertex_t], lpm: Lpm):
        try:
            from_idx = len(path) - 1 - path[::-1].index(self.dpu.get_current_from())
            left_path = path[:from_idx]
            remaining = path[from_idx:]
            try:
                to_idx = remaining.index(self.dpu.get_current_to())
                right_path = remaining[to_idx:]
                if left_path:
                    lpm.color_longest_path(left_path)
                if right_path:
                    lpm.color_longest_path(right_path)
            except ValueError:
                lpm.color_longest_path(path)
        except ValueError:
            lpm.color_longest_path(path)

    def out_degree_larger_than_one(lpm: Lpm):
        return lambda v: lpm.actualOutDegree(v) > 1

    def in_degree_larger_than_one(lpm: Lpm):
        return lambda v: lpm.actualInDegree(v) > 1

    def caculate_new_from_vertex_pos(self, path: Sequence[vertex_t], vng: MyVNGraph, dummy_vng: MyVNGraph, lpm: Lpm):
        ph = PathHelper(path)
        pos = ph.search(self.out_degree_larger_than_one(lpm))
        if pos == -1: return 
        newFrom = ph.get_at(pos)
        ptf = dummy_vng.get_vertex_pos(path[0])
        ptt = dummy_vng.get_vertex_pos(path[-1])
        dy = (ptt.y - ptf.y) / (len(path) - 1) # y轴间距
        y = ptf.y # 当前y值
        y = y + pos * dy
        x = Ge().x_position_in_line(ptf, ptt, y)
        vng.set_vertex_pos(newFrom, Point(x, y))
        dummy_vng.set_vertex_pos(newFrom, Point(x, y))
        print(f"\nnewFrom坐标：{Point(x, y)}\n")

    def caculate_new_to_vertex_pos(self, path: Sequence[vertex_t], vng: MyVNGraph, dummy_vng: MyVNGraph, lpm: Lpm):
        ph = PathHelper(path)
        pos = ph.reverse_search(self.in_degree_larger_than_one(lpm))
        if pos == -1: return
        newTo = ph.reverse_get_at(pos)
        ptf = dummy_vng.get_vertex_pos(path[0])
        ptt = dummy_vng.get_vertex_pos(path[-1])
        dy = (ptt.y - ptf.y) / (len(path) - 1) # y轴间距
        y = ptt.y, ptt.y # 当前y值

        """
        * 注意下面2行和caculateNewFromVertexPos中的区别
        """
        y = y - pos * dy
        x = Ge().x_position_in_line(ptt, ptf, y) # 顺序相反，具体的可以查看x_position_in_line的实现
        vng.set_vertex_pos(newTo, Point(x, y))
        dummy_vng.set_vertex_pos(newTo, Point(x, y))
        print(f"\nnewTo坐标：{Point(x, y)}\n")

    def remove_arc_edge_vertex_from_path(self, path: Sequence[vertex_t], g: Subgraph, lpm: Lpm):
        dpu = DrawParamUpdater(g, DrawParam())
        ph = PathHelper(path)
        predecessor = Predecessor(g)
        pos1 = ph.search(self.out_degree_larger_than_one(lpm))
        pos2 = ph.reverse_search(self.in_degree_larger_than_one(lpm))
        size = len(path) - 1

        """
        * 如果在path中找到了并联通路，则count1和count2肯定不为-1，
        * 要排除的2种情况：
        *			1、并联分支通路
        *			2、pos1 + pos2不能超过size，防止itr和ritr的越界
        """
        if (size > 1) and (pos1 != -1 and pos2 != -1) and ((pos1 + pos2) < size):
            newFrom = ph.get_at(pos1)
            newTo = ph.reverse_get_at(pos2)
            dpu.set_current_from_to(newFrom, newTo)	

            """
            * 在删除节点的同时，也应该将节点的predecessor置空
            * 这里采用一种偷懒的做法，将newTo的predecessor置空即可
            * 这样可以认为newFrom和newTo之间不存在路径
            """
            predecessor[newTo] = INVALID_VERTEX

            # 删除path中除直线分支以外的其他节点
            ph.remove(pos1, pos2)
            print(f"\nnewFrom: {newFrom}, newTo: {newTo}\n")
            lpm.printPath(path)

    # TODO 涉及DummyEdgesRecorder，实现存在问题
    # 设置分支半径
    def set_edge_arc_radius(self, radius: float, e: edge_t, g: Subgraph, vng: MyVNGraph, dummy_vng: MyVNGraph):
        der = DummyEdgesRecorder()
        der.attachGraph(g)
        if der.isDummyEdge(e):
            # 虚拟分支对应的真实分支
            ve = der[e]
            vng.set_edge_arc_radius(ve, radius)
        else:
            vng.set_edge_arc_radius(e, radius)
        dummy_vng.set_vertex_pos(e, radius)

    def set_vertex_pos(self, pt: Point, w: vertex_t, e: edge_t, g: Subgraph, vng: MyVNGraph, dummy_vng: MyVNGraph):
        der = DummyEdgesRecorder()
        der.attachGraph(g)
        dummy_vng.set_vertex_pos(w, pt)
        print(f"\n辅助节点：{w} 坐标：{pt.x}, {pt.y}")
        if der.isDummyEdge(e):
            ve = der[e] # 辅助分支对应的真实分支
            vng.set_edge_arc_radius(ve, self.current_raidus)
            if g.get_edge_uv_tuple(ve)[1] == w:
                print(f"\n非辅助节点：{w} 坐标: {pt.x}, {pt.y}")
                vng.set_vertex_pos(w, pt)
        else:
            vng.set_vertex_pos(w, pt)

    def draw_line(self, path: Sequence[vertex_t], vng: MyVNGraph, dummy_vng: MyVNGraph, g: Subgraph, lpm: Lpm):
        """
        * 这里其实并不存在所谓的“画直线”的过程
        * 对路径进行分析，从2个方向（from->, <-to）搜索path，并删除path中出度为1的节点
        * 确定新的from'和to'，并压入到sources和targets中
        """
        ptf = dummy_vng.get_vertex_pos(path[0])
        ptt = dummy_vng.get_vertex_pos(path[-1])	
        dy = (ptt.y - ptf.y) / (len(path) - 1) # y轴间距
        y = ptf.y # 当前y值
        self.caculate_new_from_vertex_pos(path, vng, dummy_vng, lpm)
        self.caculate_new_to_vertex_pos(path, vng, dummy_vng, lpm)
        self.remove_arc_edge_vertex_from_path(path, g, lpm)
        if len(path) == 0:
            return
        v = path[0]
        for w in path[1:]:
            e = g.get_edge(v, w)
            if e != INVALID_EDGE:
                self.set_edge_arc_radius(0.0, e, g, vng, dummy_vng)
                if w != path[-1]:
                    y = y + dy
                    if dummy_vng.is_vertex_set_pos(w):
                        x = Ge().x_position_in_line(ptf, ptt, y)
                        self.set_vertex_pos(Point(x, y), w, e, g, vng, dummy_vng)
                else:
                    # 这种情况表示v和w就是newFrom和newTo
                    if dummy_vng.is_vertex_set_pos(v) and dummy_vng.is_vertex_set_pos(w):
                        y = dummy_vng.get_vertex_pos(w).y
                v = w

    # 绘制弧线
    # 根据路径path计算节点的坐标和分支的半径（分支所在的圆弧的半径）
    def draw_arc(self, path: Sequence[vertex_t], vng: MyVNGraph, dummy_vng: MyVNGraph, g: Subgraph, lpm: Lpm):
        ptf = dummy_vng.get_vertex_pos(path[0])
        ptt = dummy_vng.get_vertex_pos(path[-1])	
        dy = (ptt.y - ptf.y) / (len(path) - 1) # y轴间距
        y = ptf.y # 当前y值
        if len(path) == 0:
            return
        v = path[0]
        for w in path[1:]:
            e = g.get_edge(v, w)
            if e != INVALID_EDGE:
                self.set_edge_arc_radius(self.current_raidus, e, g, vng, dummy_vng)
                if w != path[-1]:
                    y = y + dy
                    x = Ge().x_position(ptf, ptt, self.current_raidus, y)
                    self.set_vertex_pos(Point(x, y), w, e, g, vng, dummy_vng)
            v = w

    """
    * 检查路径，如果发现节点的坐标尚未设置
    * 这将这个节点加入到
    """
    def do_before_draw(self, path: Sequence[vertex_t], sources: Sequence[vertex_t], targets: Sequence[vertex_t], vng: MyVNGraph):
        is_changed = False
        if len(path) > 0:
            return is_changed
        for w in reversed(path):
            if w == path[-1] or w == path[0]:
                continue
            if vng.is_vertex_set_pos(w):
                print(f"节点{w}坐标确定")
                targets.insert(0, w)
                is_changed = True
                break
        return is_changed

    def printVNGraph(self, vng: MyVNGraph, dummy_vng: MyVNGraph):
        print("\n============================================================================\n")
        print("============================================================================\n")
        print("============================================================================\n")
        print("\nvng...\n")
        print(vng)
        print("\n\n dummy_vng...\n")
        print(dummy_vng)

    # TODO 将sg都作为g进行计算了
    def logical_draw(self,g: Subgraph, h: Hierarchy):
        # 根据原图sg创建vng
        vng = MyVNGraph(g, self.dp)
        dummy_vng = MyVNGraph(g, self.dp)
        lpm = Lpm(g)

        sources = []
        targets = []

        sources.append(g.get_source())
        targets.append(g.get_target())

        v = INVALID_VERTEX
        w = INVALID_VERTEX

        flag = False

        is_draw_line_or_arc = False

        oevs = DoubleOutNeighboursIterator(g, h)

        while len(sources) > 0 and len(targets) > 0:
            while len(sources) > 0:
                v = sources[0]
                print(f"v: {v}")
                while len(targets) > 0:
                    w = targets[0]
                    print(f"w: {w}")
                    self.dpu.update(v, w, self.predecessor, lpm, dummy_vng, g)
                    is_draw_line_or_arc = self.dpu.is_draw_line_or_arc()
                    current_radius = self.dpu.get_arc_radius()
                    oevs.changeDirection(self.dpu.is_need_change_direction())
                    path = lpm.search_longest_path(v, w, oevs)
                    if len(path) > 0:
                        if self.do_before_draw(path, sources, targets, dummy_vng):
                            print("跳出循环...")
                            flag = True
                            break
                        self.predecessor.set_predecessor(path)
                        lpm.printPath(path)
                        if self.dpu.is_draw_line_or_arc():
                            print("计算直线...")
                            self.draw_line(path, vng, dummy_vng, g, lpm)

                            """
                            * 直线段着色特殊处理
                            * 只着色 begin -> currentFrom 和 currentTo -> end 这2个区间的分支
                            """

                            self.color_line_edge_path(path, lpm)
                        else:
                            print("计算弧线...")
                            self.draw_arc(path, vng, dummy_vng, g, lpm) # 计算节点的position和分支所属的弧的半径
                            lpm.color_longest_path(path)
                        lpm.printEdgeDrawed()
                        lpm.revised_analyse_longest_path(path, sources, targets)
                        lpm.printSourcesAndTargets(sources, targets)
                        flag = True
                        self.dpu.increase_count()
                        break
                    if flag:
                        break
        print("绘制完成之后打印vng....\n")
        self.printVNGraph(vng, dummy_vng)
        return vng

    def caculate_all_parallel_edges(self, g: Subgraph, vng: MyVNGraph):
        print("\n计算并联分支的弧半径....\n")
        pec = ParallelEdgesCaculator(g, vng, self.dp.arc_ratio, self.dp.arc_ratio_coefficient)
        for e in g.get_all_edges():
            if vng.is_edge_set_arc_radius(e):
                print(f"\n分支: {e} 尚未计算...\n")
                pec.calculate(g.get_edge_uv_tuple(e)[0], g.get_edge_uv_tuple(e)[1])