# coding: utf-8

from igraph import Graph as Digraph
from test_utils import make_subgraph
from graph import Graph
from layout import SugiyamaLayout
from draw import DrawingOptions, draw_svg_image, draw_svg_image_layout

# def generate_complex_mine_graph():
#     g = Graph(Digraph(directed=True))
#     node_counter = 1
#     for i in range(20):  # 创建20个主轴
#         g.add_edge(0, node_counter)  # 所有主轴都从节点0开始
#         shaft_node = node_counter
#         node_counter += 1
#         for j in range(3):  # 每个主轴有3个分支
#             g.add_edge(shaft_node, node_counter)
#             branch_node = node_counter
#             node_counter += 1
#             for k in range(2):  # 每个分支有2个子分支
#                 g.add_edge(branch_node, node_counter)
#                 node_counter += 1
#     return g


# def read_and_create_graph(filename):
#     # Create an empty graph
#     g = Graph(Digraph(directed=True))

#     # Open the file and read line by line
#     with open(filename, 'r') as file:
#         for line in file:
#             # Split the line into components and take the first two as nodes
#             parts = line.strip().split()
#             node1, node2 = int(parts[1]), int(parts[2])
#             # Add an edge between these nodes
#             g.add_edge(node1, node2)

#     return g


# filename = 'zz_graphData.txt'
# read_and_create_graph(filename)

# g = read_and_create_graph(filename)


def main():

    g = Graph(Digraph(directed=True))

    # 测试出边规则
    # g.add_edge(0, 1).add_edge(0, 2).add_edge(1, 3).add_edge(
    #     1, 4).add_edge(1, 5).add_edge(1, 6).add_edge(1, 7).add_edge(
    #     2, 3).add_edge(2, 5).add_edge(2,8).add_edge(1,8)

    # 测试开头前三行的分布
    # g.add_edge(0, 1).add_edge(0, 2).add_edge(0, 3).add_edge(
    #     1, 4).add_edge(1, 5).add_edge(2, 6).add_edge(3, 7).add_edge(
    #     3, 5)

    # g.add_edge(99, 141).add_edge(99, 100).add_edge(98, 185).add_edge(97, 98).add_edge(97, 30).add_edge(96, 97).add_edge(95, 94).add_edge(95, 91).add_edge(94, 93).add_edge(93, 92).add_edge(92, 102).add_edge(91, 93).add_edge(90, 91).add_edge(9, 170).add_edge(89, 175).add_edge(88, 89).add_edge(88, 117).add_edge(87, 172).add_edge(87, 88).add_edge(86, 126).add_edge(85, 96).add_edge(85, 86).add_edge(84, 75).add_edge(83, 4).add_edge(82, 130).add_edge(81, 82).add_edge(8, 170).add_edge(78, 54).add_edge(77, 45).add_edge(77, 166).add_edge(76, 152).add_edge(75, 95).add_edge(75, 83).add_edge(73, 106).add_edge(72, 73).add_edge(71, 72).add_edge(7, 13).add_edge(7, 171).add_edge(69, 70).add_edge(68, 17).add_edge(68, 69).add_edge(67, 15).add_edge(66, 90).add_edge(65, 66).add_edge(64, 65).add_edge(63, 64).add_edge(62, 63).add_edge(61, 69).add_edge(61, 62).add_edge(60, 87).add_edge(
    #     60, 81).add_edge(6, 84).add_edge(6, 90).add_edge(59, 113).add_edge(59, 60).add_edge(58, 112).add_edge(58, 59).add_edge(57, 58).add_edge(54, 111).add_edge(54, 57).add_edge(53, 74).add_edge(52, 53).add_edge(51, 52).add_edge(50, 51).add_edge(5, 6).add_edge(49, 50).add_edge(48, 49).add_edge(47, 48).add_edge(46, 47).add_edge(45, 46).add_edge(44, 177).add_edge(43, 44).add_edge(42, 43).add_edge(42, 136).add_edge(41, 42).add_edge(40, 41).add_edge(4, 68).add_edge(4, 61).add_edge(39, 40).add_edge(38, 39).add_edge(38, 49).add_edge(37, 142).add_edge(36, 101).add_edge(35, 36).add_edge(34, 132).add_edge(34, 99).add_edge(33, 105).add_edge(32, 33).add_edge(31, 32).add_edge(30, 31).add_edge(3, 83).add_edge(28, 142).add_edge(26, 28).add_edge(25, 24).add_edge(25, 155).add_edge(24, 163).add_edge(23, 147).add_edge(23, 102).add_edge(22, 23).add_edge(21, 22).add_edge(21, 99)
    # g.add_edge(20, 21).add_edge(20, 38).add_edge(2, 3).add_edge(2, 129).add_edge(19, 105).add_edge(19, 20).add_edge(186, 9).add_edge(185, 7).add_edge(185, 186).add_edge(
    #     184, 11).add_edge(184, 8).add_edge(183, 45).add_edge(182, 179).add_edge(182, 183).add_edge(180, 183).add_edge(18, 19).add_edge(179, 180).add_edge(178, 179).add_edge(177, 178).add_edge(175, 131).add_edge(173, 94).add_edge(173, 172).add_edge(172, 96).add_edge(172, 92).add_edge(171, 184).add_edge(171, 17).add_edge(170, 18).add_edge(17, 18).add_edge(167, 180).add_edge(166, 165).add_edge(165, 167).add_edge(163, 143).add_edge(163, 162).add_edge(162, 161).add_edge(162, 77).add_edge(161, 159).add_edge(161, 156).add_edge(16, 53).add_edge(159, 157).add_edge(157, 156).add_edge(156, 104).add_edge(155, 26).add_edge(155, 37).add_edge(153, 76).add_edge(152, 102).add_edge(151, 153).add_edge(151, 152).add_edge(15, 16).add_edge(147, 151).add_edge(146, 48).add_edge(145, 146).add_edge(144, 145).add_edge(143, 144).add_edge(142, 104).add_edge(141, 182).add_edge(141, 46).add_edge(140, 167).add_edge(14, 15).add_edge(139, 140).add_edge(138, 44).add_edge(138, 139).add_edge(137, 43).add_edge(137, 138).add_edge(136, 137).add_edge(135, 41).add_edge(135, 136).add_edge(134, 135).add_edge(134, 40).add_edge(133, 39).add_edge(133, 134).add_edge(132, 133).add_edge(131, 67).add_edge(131, 52).add_edge(130, 87).add_edge(13, 14).add_edge(129, 173).add_edge(129, 130).add_edge(126, 89).add_edge(125, 89).add_edge(12, 8).add_edge(12, 13).add_edge(118, 125).add_edge(117, 85).add_edge(117, 126).add_edge(116, 125).add_edge(116, 88).add_edge(115, 116).add_edge(115, 118).add_edge(114, 115).add_edge(114, 118).add_edge(113, 114).add_edge(112, 113).add_edge(111, 112).add_edge(111, 57).add_edge(11, 9).add_edge(11, 12).add_edge(106, 66).add_edge(105, 34).add_edge(105, 50).add_edge(104, 143).add_edge(103, 25).add_edge(103, 37).add_edge(103, 104).add_edge(102, 24).add_edge(101, 144).add_edge(101, 102).add_edge(101, 103).add_edge(100, 48).add_edge(100, 35).add_edge(1, 2).add_edge(187, 1).add_edge(187, 5).add_edge(187, 78)
    g.add_edge(99, 141).add_edge(99, 100).add_edge(98, 185).add_edge(97, 98).add_edge(
        97, 30
    ).add_edge(96, 97).add_edge(95, 94).add_edge(95, 91).add_edge(94, 93).add_edge(
        93, 92
    ).add_edge(
        92, 98
    ).add_edge(
        91, 93
    ).add_edge(
        90, 91
    ).add_edge(
        9, 170
    ).add_edge(
        89, 175
    ).add_edge(
        88, 89
    ).add_edge(
        88, 117
    ).add_edge(
        87, 172
    ).add_edge(
        87, 88
    ).add_edge(
        86, 126
    ).add_edge(
        85, 96
    ).add_edge(
        85, 86
    ).add_edge(
        84, 75
    ).add_edge(
        83, 4
    ).add_edge(
        82, 130
    ).add_edge(
        81, 82
    ).add_edge(
        8, 170
    ).add_edge(
        78, 54
    ).add_edge(
        77, 45
    ).add_edge(
        77, 166
    ).add_edge(
        76, 152
    ).add_edge(
        75, 95
    ).add_edge(
        75, 83
    ).add_edge(
        73, 106
    ).add_edge(
        72, 73
    ).add_edge(
        71, 72
    ).add_edge(
        70, 71
    ).add_edge(
        7, 13
    ).add_edge(
        7, 171
    ).add_edge(
        69, 70
    ).add_edge(
        68, 17
    ).add_edge(
        68, 69
    ).add_edge(
        67, 15
    ).add_edge(
        66, 90
    ).add_edge(
        65, 66
    ).add_edge(
        64, 65
    ).add_edge(
        63, 64
    ).add_edge(
        62, 63
    ).add_edge(
        61, 69
    ).add_edge(
        61, 62
    ).add_edge(
        60, 87
    ).add_edge(
        60, 81
    ).add_edge(
        6, 84
    ).add_edge(
        6, 90
    ).add_edge(
        59, 113
    ).add_edge(
        59, 60
    ).add_edge(
        58, 112
    ).add_edge(
        58, 59
    ).add_edge(
        57, 58
    ).add_edge(
        54, 111
    ).add_edge(
        54, 57
    ).add_edge(
        53, 74
    ).add_edge(
        52, 53
    ).add_edge(
        51, 52
    ).add_edge(
        50, 51
    ).add_edge(
        5, 6
    ).add_edge(
        49, 50
    ).add_edge(
        48, 49
    ).add_edge(
        47, 48
    ).add_edge(
        46, 47
    ).add_edge(
        45, 46
    ).add_edge(
        44, 177
    ).add_edge(
        43, 44
    ).add_edge(
        42, 43
    ).add_edge(
        42, 136
    ).add_edge(
        41, 42
    ).add_edge(
        40, 41
    ).add_edge(
        4, 68
    ).add_edge(
        4, 61
    ).add_edge(
        39, 40
    ).add_edge(
        38, 39
    ).add_edge(
        38, 49
    ).add_edge(
        37, 142
    ).add_edge(
        36, 101
    ).add_edge(
        35, 36
    ).add_edge(
        34, 132
    ).add_edge(
        34, 99
    ).add_edge(
        33, 105
    ).add_edge(
        32, 33
    ).add_edge(
        31, 32
    ).add_edge(
        30, 31
    ).add_edge(
        3, 83
    ).add_edge(
        28, 142
    ).add_edge(
        26, 28
    ).add_edge(
        25, 24
    ).add_edge(
        25, 155
    ).add_edge(
        24, 163
    ).add_edge(
        23, 147
    ).add_edge(
        23, 102
    ).add_edge(
        22, 100
    ).add_edge(
        22, 23
    ).add_edge(
        21, 22
    ).add_edge(
        21, 99
    ).add_edge(
        20, 21
    ).add_edge(
        20, 38
    ).add_edge(
        2, 3
    ).add_edge(
        2, 129
    ).add_edge(
        19, 105
    ).add_edge(
        19, 20
    ).add_edge(
        186, 9
    ).add_edge(
        185, 7
    ).add_edge(
        185, 186
    ).add_edge(
        184, 11
    ).add_edge(
        184, 8
    )
    g.add_edge(183, 45).add_edge(182, 179).add_edge(182, 183).add_edge(
        180, 183
    ).add_edge(18, 19).add_edge(179, 180).add_edge(178, 179).add_edge(
        177, 178
    ).add_edge(
        175, 131
    ).add_edge(
        173, 94
    ).add_edge(
        173, 172
    ).add_edge(
        172, 96
    ).add_edge(
        172, 92
    ).add_edge(
        171, 184
    ).add_edge(
        171, 17
    ).add_edge(
        170, 18
    ).add_edge(
        17, 18
    ).add_edge(
        167, 180
    ).add_edge(
        166, 165
    ).add_edge(
        165, 167
    ).add_edge(
        163, 143
    ).add_edge(
        163, 162
    ).add_edge(
        162, 161
    ).add_edge(
        162, 77
    ).add_edge(
        161, 159
    ).add_edge(
        161, 156
    ).add_edge(
        16, 53
    ).add_edge(
        159, 157
    ).add_edge(
        157, 156
    ).add_edge(
        156, 104
    ).add_edge(
        155, 26
    ).add_edge(
        155, 37
    ).add_edge(
        153, 76
    ).add_edge(
        152, 102
    ).add_edge(
        151, 153
    ).add_edge(
        151, 152
    ).add_edge(
        15, 16
    ).add_edge(
        147, 151
    ).add_edge(
        146, 48
    ).add_edge(
        145, 146
    ).add_edge(
        144, 145
    ).add_edge(
        143, 144
    ).add_edge(
        142, 104
    ).add_edge(
        141, 182
    ).add_edge(
        141, 46
    ).add_edge(
        140, 167
    ).add_edge(
        14, 15
    ).add_edge(
        139, 140
    ).add_edge(
        138, 44
    ).add_edge(
        138, 139
    ).add_edge(
        137, 43
    ).add_edge(
        137, 138
    ).add_edge(
        136, 137
    ).add_edge(
        135, 41
    ).add_edge(
        135, 136
    ).add_edge(
        134, 135
    ).add_edge(
        134, 40
    ).add_edge(
        133, 39
    ).add_edge(
        133, 134
    ).add_edge(
        132, 133
    ).add_edge(
        131, 67
    ).add_edge(
        131, 52
    ).add_edge(
        130, 87
    ).add_edge(
        13, 14
    ).add_edge(
        129, 173
    ).add_edge(
        129, 130
    ).add_edge(
        126, 89
    ).add_edge(
        125, 89
    ).add_edge(
        12, 8
    ).add_edge(
        12, 13
    ).add_edge(
        118, 125
    ).add_edge(
        117, 85
    ).add_edge(
        117, 126
    ).add_edge(
        116, 125
    ).add_edge(
        116, 88
    ).add_edge(
        115, 116
    ).add_edge(
        115, 118
    ).add_edge(
        114, 115
    ).add_edge(
        114, 118
    ).add_edge(
        113, 114
    ).add_edge(
        112, 113
    ).add_edge(
        111, 112
    ).add_edge(
        111, 57
    ).add_edge(
        11, 9
    ).add_edge(
        11, 12
    ).add_edge(
        106, 66
    ).add_edge(
        105, 34
    ).add_edge(
        105, 50
    ).add_edge(
        104, 143
    ).add_edge(
        103, 25
    ).add_edge(
        103, 37
    ).add_edge(
        103, 104
    ).add_edge(
        102, 24
    ).add_edge(
        101, 144
    ).add_edge(
        101, 102
    ).add_edge(
        101, 103
    ).add_edge(
        100, 48
    ).add_edge(
        100, 35
    ).add_edge(
        1, 2
    ).add_edge(
        187, 1
    ).add_edge(
        187, 5
    ).add_edge(
        187, 78
    )

    # g.add_edge(0, 1).add_edge(0, 2).add_edge(
    #     0, 3).add_edge(1, 5).add_edge(5, 8).add_edge(8, 9).add_edge(9, 15).add_edge(15, 17).add_edge(1, 7).add_edge(7, 16).add_edge(16, 17).add_edge(2, 4).add_edge(4, 6).add_edge(
    #     6, 7).add_edge(11, 10).add_edge(2, 11).add_edge(11, 19).add_edge(19, 20).add_edge(17, 20).add_edge(20, 23).add_edge(23, 24).add_edge(11, 10).add_edge(
    #     10, 16).add_edge(2, 27).add_edge(27, 11).add_edge(11, 19).add_edge(17, 20).add_edge(20, 23).add_edge(23, 24).add_edge(24, 26).add_edge(3, 13).add_edge(13, 14).add_edge(
    #     3, 12).add_edge(12, 14).add_edge(14, 18).add_edge(18, 21).add_edge(21, 22).add_edge(22, 25).add_edge(25, 26).add_edge(27, 8)

    # 遗传算法中的 一个小图
    # g.add_edge(0, 1).add_edge(0, 5).add_edge(1, 2).add_edge(
    #     1, 3).add_edge(2, 4).add_edge(3, 4).add_edge(2, 3).add_edge(4, 5)

    # 流体网络简化的图
    # g.add_edge(1, 2).add_edge(1, 7).add_edge(7, 8).add_edge(
    #     2, 8).add_edge(2, 4).add_edge(8, 3).add_edge(3, 4).add_edge(
    #     3, 9).add_edge(4, 5).add_edge(9, 5).add_edge(9, 10).add_edge(7, 10).add_edge(10, 6).add_edge(5, 6)

    # 自己画的另一个复杂图
    # g.add_edge(0, 1).add_edge(0, 3).add_edge(
    #     3, 5).add_edge(4, 5).add_edge(3, 4).add_edge(5, 6).add_edge(0, 8).add_edge(8, 9).add_edge(9, 11).add_edge(1, 2).add_edge(2, 7).add_edge(7, 11).add_edge(11, 13).add_edge(
    #     13, 17).add_edge(17, 18).add_edge(18, 19).add_edge(19, 20).add_edge(4, 10).add_edge(10, 12).add_edge(12, 16).add_edge(10, 16).add_edge(8, 12).add_edge(
    #     6, 15).add_edge(15, 25).add_edge(6, 14).add_edge(14, 15).add_edge(14, 25).add_edge(25, 31).add_edge(31, 40).add_edge(31, 39).add_edge(39, 44).add_edge(44, 45).add_edge(
    #     40, 45).add_edge(16, 22).add_edge(22, 24).add_edge(24, 30).add_edge(30, 43).add_edge(16, 21).add_edge(22, 23).add_edge(13, 29).add_edge(29, 41).add_edge(20, 21).add_edge(
    #     21, 23).add_edge(23, 26).add_edge(26, 27).add_edge(27, 38).add_edge(38, 39).add_edge(39, 40).add_edge(27, 28).add_edge(28, 29).add_edge(28, 32).add_edge(32, 33).add_edge(33, 35).add_edge(
    #     32, 34).add_edge(33, 34).add_edge(34, 36).add_edge(36, 37).add_edge(35, 37).add_edge(37, 41).add_edge(41, 42).add_edge(42, 43).add_edge(43, 44).add_edge(34, 38)

    # 拓扑数据3的
    # g.add_edge(0, 1).add_edge(0, 6).add_edge(6, 7).add_edge(
    #     1, 7).add_edge(1, 2).add_edge(2, 3).add_edge(2, 4).add_edge(
    #     3, 4).add_edge(3, 5).add_edge(4, 5).add_edge(5, 6)

    # 拓扑数据4
    # g.add_edge(1, 2).add_edge(2, 3).add_edge(2, 4).add_edge(
    #     3, 4).add_edge(3, 5).add_edge(4, 5).add_edge(5, 6).add_edge(
    #     5, 6).add_edge(6, 7).add_edge(7, 8).add_edge(2, 9).add_edge(9, 11).add_edge(9, 10).add_edge(11, 13).add_edge(
    #     10, 11).add_edge(10, 12).add_edge(10, 12).add_edge(11, 12).add_edge(
    #     12, 13).add_edge(13, 7)

    # g.add_edge(0, 1).add_edge(1, 2).add_edge(2, 3).add_edge(
    #     3, 4).add_edge(3, 4).add_edge(4, 5).add_edge(5, 6).add_edge(
    #     6, 8).add_edge(8, 14).add_edge(14, 15).add_edge(15, 16).add_edge(6, 7).add_edge(7, 12).add_edge(8, 9).add_edge(
    #     9, 12).add_edge(9, 10).add_edge(10, 11).add_edge(11, 13).add_edge(
    #     12, 13).add_edge(13, 16).add_edge(16, 17).add_edge(5, 17).add_edge(17, 18).add_edge(
    #     2, 18).add_edge(18, 19).add_edge(2, 19).add_edge(19, 22).add_edge(
    #     1, 20).add_edge(20, 21).add_edge(1, 26).add_edge(21, 22).add_edge(22, 23).add_edge(23, 24).add_edge(24, 25).add_edge(26, 21)

    #     g.add_edge(0, 1).add_edge(0, 2).add_edge(
    #         0, 3).add_edge(1, 5).add_edge(5, 8).add_edge(8, 9).add_edge(9, 15).add_edge(15, 17).add_edge(1, 7).add_edge(7, 16).add_edge(16, 17).add_edge(2, 4).add_edge(4, 6).add_edge(
    #         6, 7).add_edge(11, 10).add_edge(10, 16).add_edge(2, 11).add_edge(11, 19).add_edge(19, 20).add_edge(17, 20).add_edge(20, 23).add_edge(23, 24).add_edge(11, 10).add_edge(
    #         10, 16).add_edge(2, 27).add_edge(27, 11).add_edge(11, 19).add_edge(17, 20).add_edge(20, 23).add_edge(23, 24).add_edge(24, 26).add_edge(3, 13).add_edge(13, 14).add_edge(
    #         3, 12).add_edge(12, 14).add_edge(14, 18).add_edge(18, 21).add_edge(21, 22).add_edge(22, 25).add_edge(25, 26).add_edge(27, 8)

    #     # g.add_edge(0, 1).add_edge(0, 2).add_edge(
    #     #     0,3).add_edge(1, 5).add_edge(5,8).add_edge(8,9).add_edge(9,15).add_edge(15,17).add_edge(1,7).add_edge(7,16).add_edge(16, 17).add_edge(2,4).add_edge(4,6).add_edge(
    #     #     6,7).add_edge(11, 10).add_edge(10,16).add_edge(2,11).add_edge(11,19).add_edge(19,20).add_edge(17,20).add_edge(20,23).add_edge(23, 24).add_edge(11, 10).add_edge(
    #     #     10,16).add_edge(2,27).add_edge(27,11).add_edge(11,19).add_edge(17,20).add_edge(20,23).add_edge(23, 24).add_edge(24,26).add_edge(3,13).add_edge(13,14).add_edge(
    #     #     3,12).add_edge(12,14).add_edge(14,18).add_edge(18,21).add_edge(21, 22).add_edge(22,25).add_edge(25, 26).add_edge(27,8)

    #     # g.add_edge(0, 1).add_edge(0, 2).add_edge(
    #     #     1, 3).add_edge(2, 4).add_edge(1, 4).add_edge(2, 3).add_edge(3, 6).add_edge(3, 5).add_edge(
    #     #     4, 6).add_edge(4, 5).add_edge(2, 7).add_edge(
    #     #     7, 8).add_edge(4, 8).add_edge(7, 6)

    #     g.add_edge(0, 1).add_edge(0, 2).add_edge(
    #         0, 3).add_edge(1, 5).add_edge(5, 8).add_edge(8, 9).add_edge(9, 15).add_edge(15, 17).add_edge(7, 16).add_edge(16, 17).add_edge(2, 4).add_edge(4, 6).add_edge(
    #         6, 7).add_edge(11, 10).add_edge(10, 16).add_edge(2, 11).add_edge(11, 19).add_edge(19, 20).add_edge(17, 20).add_edge(20, 23).add_edge(23, 24).add_edge(11, 10).add_edge(
    #         10, 16).add_edge(2, 27).add_edge(11, 19).add_edge(17, 20).add_edge(20, 23).add_edge(23, 24).add_edge(24, 26).add_edge(3, 13).add_edge(13, 14).add_edge(
    #         3, 12).add_edge(12, 14).add_edge(14, 18).add_edge(18, 21).add_edge(21, 22).add_edge(22, 25).add_edge(25, 26).add_edge(27, 8)

    # g.add_edge(0, 1).add_edge(0, 5).add_edge(1, 3).add_edge(
    #     1, 2).add_edge(2, 5).add_edge(3, 2).add_edge(3, 4).add_edge(5, 4)
    # g.add_edge(0, 1).add_edge(0, 2).add_edge(1, 2).add_edge(
    #     1, 3).add_edge(2, 3)
    # g.add_edge(0, 1).add_edge(2, 0).add_edge(1, 2).add_edge(
    #     3, 1).add_edge(2, 3)  # 两个圈的
    # g.add_edge(0, 1).add_edge(0, 2).add_edge(0, 6).add_edge(
    #     1, 6).add_edge(1, 3).add_edge(6, 3).add_edge(2, 3)

    # g.add_edge(0, 1).add_edge(0, 2).add_edge(
    #     1, 3).add_edge(2, 4).add_edge(2, 3).add_edge(3, 4).add_edge(1, 5).add_edge(4, 5)

    # g.add_edge(0, 1).add_edge(0, 6).add_edge(
    #     1, 2).add_edge(1, 7).add_edge(2, 3).add_edge(2, 4).add_edge(3, 4).add_edge(3, 5).add_edge(4, 5).add_edge(5, 6).add_edge(6, 7)

    # g.add_edge(0, 1).add_edge(1, 2).add_edge(
    #     1, 3).add_edge(2, 3).add_edge(2, 4).add_edge(3, 4).add_edge(4, 5).add_edge(4, 5).add_edge(5, 6).add_edge(6, 7).add_edge(1, 8).add_edge(8, 10).add_edge(8, 9).add_edge(
    #     10, 12).add_edge(9, 10).add_edge(9, 11).add_edge(9, 11).add_edge(10, 11).add_edge(11, 12).add_edge(12, 6)

    # g.add_edge(0, 1).add_edge(1, 2).add_edge(
    #     2, 3).add_edge(3, 4).add_edge(3, 4).add_edge(4, 5).add_edge(5, 6).add_edge(6, 8).add_edge(8, 14).add_edge(14, 15).add_edge(15, 16).add_edge(6, 7).add_edge(7, 12).add_edge(
    #     8, 9).add_edge(9, 12).add_edge(9, 10).add_edge(10, 11).add_edge(11, 13).add_edge(12, 13).add_edge(13, 16).add_edge(16, 17).add_edge(5, 17).add_edge(
    #     17, 18).add_edge(2, 18).add_edge(18, 19).add_edge(2, 19).add_edge(19, 22).add_edge(1, 20).add_edge(20, 21).add_edge(1, 27).add_edge(21, 22).add_edge(22, 23).add_edge(23, 24).add_edge(
    #     24, 25)

    # g.add_edge(0, 11).add_edge(1, 6).add_edge(2, 18).add_edge(2, 17).add_edge(
    #     2, 12).add_edge(7, 12).add_edge(8, 15).add_edge(8, 4).add_edge(8, 1).add_edge(
    #     9, 3).add_edge(9, 1).add_edge(10, 1).add_edge(11, 6).add_edge(13, 6).add_edge(
    #     13, 1).add_edge(13, 12).add_edge(13, 7).add_edge(16, 4).add_edge(17, 1).add_edge(
    #     18, 15).add_edge(19, 1).add_edge(19, 14).add_edge(19, 3).add_edge(4, 0).add_edge(
    #     4, 16).add_edge(4, 9).add_edge(5, 15).add_edge(5, 0).add_edge(6, 11).add_edge(6, 13).add_edge(7, 13)

    # g.add_edge(0, 1).add_edge(0, 2).add_edge(1, 3).add_edge(1, 4).add_edge(
    #     2, 3).add_edge(3, 4).add_edge(3, 5).add_edge(3, 8).add_edge(3, 9).add_edge(
    #     6, 7).add_edge(10, 11).add_edge(10, 12).add_edge(12, 13).add_edge(13, 10)

    # g.add_edge(20, 5).add_edge(20, 4).add_edge(19, 3).add_edge(19, 7).add_edge(19, 10).add_edge(19, 18).add_edge(
    #     8, 7).add_edge(15, 10).add_edge(15, 18).add_edge(15, 11).add_edge(17, 13).add_edge(
    #     5, 4).add_edge(3, 4).add_edge(3, 12).add_edge(18, 1).add_edge(18, 11).add_edge(
    #     13, 11).add_edge(12, 0).add_edge(1, 9).add_edge(11, 16).add_edge(2, 4).add_edge(
    #     9, 14).add_edge(14, 6).add_edge(20, 14).add_edge(19, 5).add_edge(
    #     19, 4)

    make_subgraph(g)
    layout = SugiyamaLayout(g, attrs=None)
    c = layout.run()
    print("将虚拟节点去掉的交叉边", c)
    # print('===========', c.edges())
    # for p in c.edges():
    #     print(p.points[0])
    # for x, y in p.points:
    #     print(x, y)
    opts = DrawingOptions()
    # opts.labels[0] = "a"
    # opts.labels[1] = "b"
    # opts.labels[2] = "c"

    # opts.colors[0] = "blue"
    # opts.colors[1] = "green"
    # opts.edge_colors[(0, 1)] = "red"
    image = draw_svg_image_layout(layout, opts)  # 这里面还有一次  SugiyamaLayout()
    image.save("cross_ggggg.svg")


if __name__ == "__main__":
    main()
