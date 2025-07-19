# from copy import deepcopy
# import random


class Hello:

    a = 1
    b = [1, 2, 3]

    # def __init__(self) -> None:
    #     self.a = random.random()


class ChildHello(Hello):
    c = 3


def test_hello():
    x = Hello()
    print(x.a, x.b, id(x.b))
    assert (x.a == 1)


# def test_hello_2():
#     x = Hello()
#     y = deepcopy(x)
#     x.b[0] = 100
#     # assert (x.b[0] != y.b[0])
#     assert (id(x.b) != id(y.b))
#     # print(y.a, y.b, id(y.b))


def test_hello_3():
    x = Hello()
    y = Hello()
    # x.a = 100
    print(id(x.a), id(y.a))
    assert (id(x.a) == id(y.a))


def test_hello_4():
    x = Hello()
    y = ChildHello()
    assert (type(x) == Hello)
    # assert (type(y) == Hello)
    assert (type(y) == ChildHello)

# c = [3, 4, 5]
# d = deepcopy(c)
# c[0] = 300
# print(c, d, id(c), id(d))
