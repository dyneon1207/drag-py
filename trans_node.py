def ing_number(u, v, graph):  # 每个小分层的交叉数
    count: int = 0
    for out_u in graph.neighbors(u, mode='out'):
        for out_v in graph.neighbors(v, mode='out'):
            if graph.vs[out_v]['pos'] < graph.vs[out_u]['pos']:
                count += 1
    for in_u in graph.neighbors(u, mode='in'):
        for in_v in graph.neighbors(v, mode='in'):
            if graph.vs[in_v]['pos'] < graph.vs[in_u]['pos']:
                count += 1

    return count


def transpose(ordering, graph):  # 两两交换节点
    improved: bool = True
    k: int = 0
    while improved:
        improved = False
        for layer in ordering:
            for i in range(len(layer)-1):
                old = ing_number(layer[i], layer[i + 1], graph)
                graph.vs[layer[i]]['pos'], graph.vs[layer[i + 1]
                                                    ]['pos'] = graph.vs[layer[i+1]]['pos'], graph.vs[layer[i]]['pos']
                # print('old', old)
                next = ing_number(layer[i + 1], layer[i], graph)
                # print('next', next)
                # diff = old - next
                if old > next:
                    improved = True
                    layer[i], layer[i + 1] = layer[i + 1], layer[i]
                else:
                    graph.vs[layer[i]]['pos'], graph.vs[layer[i + 1]
                                                        ]['pos'] = graph.vs[layer[i+1]]['pos'], graph.vs[layer[i]]['pos']

        k += 1