import igraph as ig
import numpy as np
import random
import time


def create_graph(num_vertices, edges):
    graph = ig.Graph(directed=True)
    graph.add_vertices(num_vertices)
    graph.add_edges(edges)
    return graph


def update_node_positions(graph, ordering):
    for layer in ordering:
        for i, node in enumerate(layer):
            graph.vs[node]['pos'] = i
    return graph


def mark_node(graph, ordering):
    for layer in ordering:
        for j, node in enumerate(layer):
            graph.vs[node]['mark'] = j + 1
    return graph


def logistic_tent_map(x, r):
    if x < 0.5:
        return (r * x * (1 - x) + (4 - r) * x / 2) % 1
    else:
        return (r * x * (1 - x) + (4 - r) * (1 - x) / 2) % 1


def chaotic_shuffle(layer, seed, chaotic_map):
    if len(layer) <= 2:
        return layer  # 如果layer只有1个或2个元素，则直接返回，不进行混乱排序
    np.random.seed(int(seed * 10000))
    r = 4
    x = seed
    order = []

    for i in range(1, len(layer) - 1):
        x = chaotic_map(x, r)
        order.append(x)

    sorted_indices = np.argsort(order)
    return [layer[0]] + [layer[i + 1] for i in sorted_indices] + [layer[-1]]


def gravity_heuristics(ordering, graph):
    sorted_ordering = []
    for layer in ordering:
        if len(layer) <= 2:
            sorted_ordering.append(layer)
            continue
        middle_nodes = layer[1:-1]
        sorted_layer = sorted(middle_nodes, key=lambda node: weight(
            node, graph.neighbors(node, mode='in'), graph))
        sorted_ordering.append([layer[0]] + sorted_layer + [layer[-1]])
    return sorted_ordering


def transpose(ordering, graph):
    improved = True
    while improved:
        improved = False
        for layer in ordering:
            if len(layer) <= 2:  # 如果这一层的节点数小于等于2，则不进行任何操作
                continue
            for i in range(1, len(layer) - 2):  # 只遍历中间节点，确保首尾节点不动
                old_crossings = ing_number(layer[i], layer[i + 1], graph)

                # 交换位置
                graph.vs[layer[i]]['pos'], graph.vs[layer[i + 1]
                                                    ]['pos'] = graph.vs[layer[i + 1]]['pos'], graph.vs[layer[i]]['pos']
                new_crossings = ing_number(layer[i + 1], layer[i], graph)

                if old_crossings > new_crossings:
                    improved = True
                    layer[i], layer[i + 1] = layer[i + 1], layer[i]
                else:
                    # 恢复原位置
                    graph.vs[layer[i]]['pos'], graph.vs[layer[i + 1]
                                                        ]['pos'] = graph.vs[layer[i + 1]]['pos'], graph.vs[layer[i]]['pos']
    return ordering


def earn_populations(num_populations, ordering):
    populations = []
    for _ in range(num_populations):
        seed = np.random.rand()
        chaotic_sorted_layers = [chaotic_shuffle(
            layer, seed, logistic_tent_map) for layer in ordering]
        populations.append(chaotic_sorted_layers)
    return populations


def calculate_reverse_individual(ordering, graph):
    reverse_individual = []
    for sublist in ordering:
        if len(sublist) <= 2:
            reverse_individual.append(sublist)
            continue

        max_pos = max(graph.vs[i]['mark'] for i in sublist[1:-1])
        min_pos = min(graph.vs[i]['mark'] for i in sublist[1:-1])
        reverse_sublist = [max_pos + min_pos - graph.vs[i]['mark']
                           for i in sublist[1:-1]]

        reverse_order = []
        sublist_copy = sublist[1:-1]
        for mark in reverse_sublist:
            for i, node_pos in enumerate(sublist_copy):
                if graph.vs[node_pos]['mark'] == mark:
                    reverse_order.append(sublist_copy.pop(i))
                    break

        reverse_individual.append([sublist[0]] + reverse_order + [sublist[-1]])

    return reverse_individual


def earn_reverse_population(populations, graph):
    reverse_individual_populations = []
    for i in populations:
        reverse_individual = calculate_reverse_individual(i, graph)
        reverse_individual_populations.append(reverse_individual)
    return reverse_individual_populations


def gather_populations(populations, reverse_individual_populations):
    return populations + reverse_individual_populations


def count_layer_crossings(graph, ordering, layer):
    upper = ordering[layer - 1]
    count = 0
    for i in range(len(upper) - 1):
        for u in graph.neighbors(upper[i], mode='out'):
            j = graph.vs[u]['pos']
            for s in range(i + 1, len(upper)):
                for v in graph.neighbors(upper[s], mode='out'):
                    t = graph.vs[v]['pos']
                    if (s > i and t < j) or (s < i and t > j):
                        count += 1
    return count


def count_crossings(graph, ordering):
    update_node_positions(graph, ordering)
    count = 0
    for i in range(1, len(ordering)):
        count += count_layer_crossings(graph, ordering, i)
    return count


def sorted_population(graph, new_populations):
    fitness_values = []
    for ordering in new_populations:
        fitness_values.append(count_crossings(graph, ordering))
    sorted_indices = np.argsort(fitness_values)
    sorted_population = [new_populations[i] for i in sorted_indices]
    return sorted_population


def ing_number(u, v, graph):
    if u == 0 or v == 0 or u == len(graph.vs) - 1 or v == len(graph.vs) - 1:
        return 0

    count = 0
    for out_u in graph.neighbors(u, mode='out'):
        for out_v in graph.neighbors(v, mode='out'):
            if graph.vs[out_v]['pos'] < graph.vs[out_u]['pos']:
                count += 1
    for in_u in graph.neighbors(u, mode='in'):
        for in_v in graph.neighbors(v, mode='in'):
            if graph.vs[in_v]['pos'] < graph.vs[in_u]['pos']:
                count += 1

    return count


def weight(u, neighbours, graph):
    count = len(neighbours)
    if count == 0:
        return graph.vs[u]['pos']
    return sum(graph.vs[v]['pos'] for v in neighbours) / count


def Reverse_gravity_heuristic(ordering, graph):
    ed_ordering = []
    for layer in ordering[::-1]:
        if len(layer) <= 2:
            ed_ordering.append(layer)
            continue
        middle_nodes = layer[1:-1]
        sorted_layer = sorted(middle_nodes, key=lambda node: weight(
            node, graph.neighbors(node, mode='out'), graph))
        ed_ordering.append([layer[0]] + sorted_layer + [layer[-1]])
    return ed_ordering[::-1]


def update_position(particle, graph):
    particle = gravity_heuristics(particle, graph)
    update_node_positions(graph, particle)
    particle = transpose(particle, graph)
    particle = Reverse_gravity_heuristic(particle, graph)
    update_node_positions(graph, particle)
    particle = transpose(particle, graph)
    return particle


# Execution part
num_vertices = 444
edges = [(0, 156), (1, 2), (1, 157), (2, 75), (3, 55), (3, 62), (4, 5), (5, 76), (5, 390), (6, 142), (6, 166), (7, 141), (8, 440), (9, 8), (9, 10), (10, 7), (10, 11), (11, 12), (12, 13), (13, 14), (14, 170), (15, 419), (16, 17), (17, 18), (17, 306), (18, 19), (18, 302), (19, 20), (19, 293), (20, 21), (20, 294), (21, 127), (21, 295), (22, 137), (23, 22), (23, 131), (24, 25), (25, 122), (26, 27), (27, 28), (28, 29), (29, 329), (30, 91), (30, 112), (31, 32), (32, 93), (33, 264), (34, 35), (34, 197), (35, 36), (36, 37), (37, 38), (38, 116), (38, 214), (39, 40), (40, 146), (41, 42), (42, 43), (43, 44), (44, 45), (45, 46), (46, 47), (47, 48), (48, 49), (49, 68), (50, 99), (50, 404), (51, 52), (52, 53), (52, 100), (53, 54), (53, 101), (54, 73), (54, 405), (55, 56), (55, 63), (56, 57), (57, 58), (58, 59), (59, 164), (60, 82), (61, 13), (62, 63), (62, 423), (63, 64), (64, 65), (65, 66), (66, 67), (67, 98), (69, 75), (69, 380), (70, 129), (71, 139), (71, 267), (72, 50), (73, 74), (74, 110), (75, 3), (76, 69), (77, 78), (77, 88), (78, 108), (79, 80), (79, 377), (80, 105), (80, 371), (81, 337), (82, 83), (83, 85), (84, 90), (85, 84), (86, 85), (87, 83), (87, 86), (88, 89), (89, 26), (89, 90), (90, 153), (91, 92), (91, 276), (92, 31), (92, 216), (93, 95), (93, 233), (93, 234), (94, 22), (95, 23), (95, 251), (95, 253), (96, 123), (97, 30), (97, 307), (98, 60), (99, 51), (99, 417), (100, 101), (101, 411), (102, 103), (102, 412), (103, 104), (103, 106), (104, 80), (104, 107), (105, 77), (105, 375), (106, 107), (107, 413), (108, 81), (109, 110), (109, 408), (110, 79), (111, 61), (111, 342), (112, 275), (113, 35), (113, 114), (114, 36), (114, 115), (115, 37), (115, 273), (116, 117), (117, 39), (117, 118), (118, 40), (118, 119), (119, 120), (120, 272), (121, 150), (121, 286), (122, 261), (123, 124), (124, 125), (125, 126), (126, 44), (127, 128), (128, 130), (128, 300), (129, 94), (130, 70), (131, 24), (131, 33), (132, 96), (133, 132), (134, 133), (135, 134), (135, 265), (136, 71), (136, 135), (137, 136), (137, 245), (138, 140), (139, 138), (140, 149), (141, 16), (142, 15), (142, 152), (143, 88), (143, 379), (144, 86), (144, 143), (145, 111), (146, 147), (147, 148), (148, 149), (149, 151), (150, 148), (150, 291), (151, 41), (152, 9), (152, 438), (153, 6), (153, 154), (154, 441), (155, 0), (155, 4), (155, 402), (156, 1), (157, 158), (158, 159), (159, 160), (160, 161), (161, 162), (162, 163), (163, 109), (164, 165), (165, 60), (166, 167), (167, 168), (168, 169), (169, 11), (170, 171), (171, 172), (172, 173), (173, 174), (174, 175), (175, 176), (176, 177), (177, 178), (178, 179), (179, 180), (180, 181), (181, 182), (182, 183), (183, 184), (184, 185), (185, 186), (186, 187), (187, 188), (188, 189), (189, 190), (190, 191), (191, 192), (192, 193), (193, 194), (194, 195), (195, 196), (196, 49), (197, 198), (198, 199), (199, 200), (200, 201), (201, 202),
         (202, 203), (203, 204), (204, 205), (205, 206), (206, 207), (207, 208), (208, 209), (209, 210), (210, 211), (211, 212), (212, 213), (213, 45), (214, 215), (215, 39), (216, 217), (217, 218), (218, 219), (219, 220), (220, 221), (221, 222), (222, 223), (223, 224), (224, 225), (225, 226), (226, 227), (227, 228), (228, 229), (229, 230), (230, 231), (231, 232), (232, 44), (233, 94), (234, 235), (235, 236), (236, 237), (237, 238), (238, 239), (239, 240), (240, 241), (241, 242), (242, 243), (243, 244), (244, 124), (245, 246), (246, 247), (247, 248), (248, 249), (249, 250), (250, 123), (251, 252), (252, 33), (253, 254), (254, 255), (255, 256), (256, 257), (257, 258), (258, 259), (259, 260), (260, 96), (261, 262), (262, 263), (263, 96), (264, 122), (265, 266), (266, 132), (267, 268), (268, 269), (269, 270), (270, 271), (271, 41), (272, 140), (273, 274), (274, 116), (275, 113), (276, 277), (277, 278), (278, 279), (279, 280), (280, 281), (281, 282), (282, 283), (283, 284), (284, 285), (285, 121), (286, 287), (287, 288), (288, 289), (289, 290), (290, 42), (291, 292), (292, 151), (293, 91), (294, 92), (295, 296), (296, 297), (297, 298), (298, 299), (299, 94), (300, 301), (301, 129), (302, 303), (303, 304), (304, 305), (305, 34), (306, 97), (307, 308), (308, 309), (309, 310), (310, 311), (311, 312), (312, 313), (313, 314), (314, 315), (315, 316), (316, 317), (317, 318), (318, 319), (319, 320), (320, 321), (321, 322), (322, 323), (323, 324), (324, 325), (325, 326), (326, 327), (327, 328), (328, 46), (329, 330), (330, 331), (331, 332), (332, 333), (333, 334), (334, 335), (335, 336), (336, 97), (337, 338), (338, 339), (339, 340), (340, 341), (341, 145), (342, 343), (343, 344), (344, 345), (345, 346), (346, 347), (347, 348), (348, 349), (349, 350), (350, 351), (351, 352), (352, 353), (353, 354), (354, 355), (355, 356), (356, 357), (357, 358), (358, 359), (359, 360), (360, 361), (361, 362), (362, 363), (363, 364), (364, 365), (365, 366), (366, 367), (367, 368), (368, 369), (369, 370), (370, 48), (371, 372), (372, 373), (373, 374), (374, 81), (375, 376), (376, 108), (377, 378), (378, 143), (379, 84), (380, 381), (381, 382), (382, 383), (383, 384), (384, 385), (385, 386), (386, 387), (387, 388), (388, 389), (389, 87), (390, 391), (391, 392), (392, 393), (393, 394), (394, 395), (395, 396), (396, 397), (397, 398), (398, 399), (399, 400), (400, 401), (401, 82), (402, 403), (403, 72), (404, 51), (405, 406), (406, 407), (407, 79), (408, 409), (409, 410), (410, 144), (411, 102), (412, 106), (413, 414), (414, 415), (415, 416), (416, 81), (417, 418), (418, 100), (419, 420), (420, 421), (421, 422), (422, 16), (423, 424), (424, 425), (425, 426), (426, 427), (427, 428), (428, 429), (429, 430), (430, 431), (431, 432), (432, 433), (433, 434), (434, 435), (435, 436), (436, 437), (437, 15), (438, 439), (439, 7), (440, 141), (441, 442), (442, 443), (443, 8)]

ordering = [[155], [4, 0, 402], [5, 156, 403], [390, 76, 1, 72], [391, 2, 69, 157, 50], [392, 75, 380, 158, 404, 99], [393, 3, 381, 159, 51, 417], [394, 62, 55, 382, 160, 52, 418], [423, 395, 63, 56, 383, 161, 53, 100], [424, 396, 64, 57, 384, 162, 54, 101], [425, 397, 65, 58, 385, 163, 73, 405, 411], [426, 398, 66, 59, 386, 109, 74, 406, 102], [427, 399, 67, 164, 387, 408, 110, 407, 103, 412], [428, 400, 98, 165, 388, 409, 79, 104, 106], [429, 401, 60, 389, 410, 377, 80, 107], [430, 82, 87, 144, 378, 371, 105, 413], [431, 83, 86, 143, 372, 77, 375, 414], [432, 85, 379, 88, 373, 78, 376, 415], [433, 84, 89, 374, 108, 416], [434, 90, 26, 81], [435, 153, 27, 337], [436, 154, 6, 28, 338], [437, 441, 142, 29, 166, 339], [15, 442, 152, 329, 167, 340], [419, 443, 438, 9, 330, 168, 341], [420, 8, 439, 10, 331, 169, 145], [421, 440, 7, 332, 11, 111], [422, 141, 333, 342, 12, 61], [16, 334, 343, 13], [17, 335, 344, 14], [18, 306, 336, 345, 170], [19, 302, 97, 346, 171], [20, 293, 30, 303, 307, 347, 172], [294, 21, 91, 112, 304, 308, 348, 173], [92, 295, 127, 276, 275, 305, 309, 349, 174], [216, 31, 296, 128, 277,
                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          113, 34, 310, 350, 175], [217, 32, 297, 130, 300, 278, 114, 35, 197, 311, 351, 176], [218, 93, 298, 70, 301, 279, 115, 36, 198, 312, 352, 177], [219, 234, 95, 233, 299, 129, 280, 273, 37, 199, 313, 353, 178], [220, 235, 253, 251, 23, 94, 281, 274, 38, 200, 314, 354, 179], [221, 236, 254, 252, 131, 22, 282, 116, 214, 201, 315, 355, 180], [222, 237, 255, 33, 24, 137, 283, 117, 215, 202, 316, 356, 181], [223, 238, 256, 264, 25, 245, 136, 284, 118, 39, 203, 317, 357, 182], [224, 239, 257, 122, 135, 246, 71, 285, 119, 40, 204, 318, 358, 183], [225, 240, 258, 261, 134, 265, 247, 267, 139, 121, 120, 146, 205, 319, 359, 184], [226, 241, 259, 262, 133, 266, 248, 286, 268, 138, 150, 272, 147, 206, 320, 360, 185], [227, 242, 260, 263, 132, 249, 287, 269, 291, 140, 148, 207, 321, 361, 186], [228, 243, 96, 250, 288, 270, 292, 149, 208, 322, 362, 187], [229, 244, 123, 289, 271, 151, 209, 323, 363, 188], [230, 124, 290, 41, 210, 324, 364, 189], [231, 125, 42, 211, 325, 365, 190], [232, 126, 43, 212, 326, 366, 191], [44, 213, 327, 367, 192], [45, 328, 368, 193], [46, 369, 194], [47, 370, 195], [48, 196], [49], [68]]
graph = create_graph(num_vertices, edges)
mark_node(graph, ordering)
num_populations = 200

populations = earn_populations(num_populations, ordering)
reverse_individual_populations = earn_reverse_population(populations, graph)
new_populations = gather_populations(
    populations, reverse_individual_populations)
sorte_population = sorted_population(graph, new_populations)
# for i in sorte_population:
# print(i)
for i in range(len(sorte_population)):
    sorte_population[i] = Reverse_gravity_heuristic(sorte_population[i], graph)
    # print('----------------', sorte_population[i])
    # crossing = count_crossings(graph, sorte_population[i])
    # print(crossing)


start = time.time()
for i in range(100):
    sorte_population[i] = update_position(sorte_population[i], graph)
sorte_population = sorted_population(graph, sorte_population)
crossing = count_crossings(graph, sorte_population[0])
print(sorte_population[0])
print(crossing)
