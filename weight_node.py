
def weight(u, neighbours, graph):
    count = 0
    sum_ = 0
    for v in neighbours:
        sum_ += graph.vs[v]['pos']
        count += 1

    if count == 0:
        return graph.vs[u]['pos']

    return sum_ / count


def gravity_heuristics(ordering,graph):  ### 顺序重心启发式
    sorted_ordering = []
    for layer in ordering:   ####他是一层一层来的，每进行完一层它的pos值都会更新
        sorted_layer = sorted(layer, key=lambda node: weight(node, graph.neighbors(node, mode='in'), graph))
        for j, node in enumerate(sorted_layer):
            graph.vs[node]['pos'] = j 
        sorted_ordering.append(sorted_layer)

    return  sorted_ordering     

def Reverse_gravity_heuristic(ordering,graph):  ### 逆序重心启发式
    ed_ordering = []
    for layer in ordering[::-1]:
        sorted_layer = sorted(layer, key=lambda node: weight(node, graph.neighbors(node, mode='out'), graph))
        for j, node in enumerate(sorted_layer):
            graph.vs[node]['pos'] = j 
        ed_ordering.append(sorted_layer)
    ed_ordering = ed_ordering[::-1]  
    return ed_ordering