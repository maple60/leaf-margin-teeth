import numpy as np
from skimage.draw import polygon


def leaf():
    vertices = np.array(
        [
            (10, 55),
            (25, 25),
            (35, 37),
            (45, 25),
            (55, 37),
            (65, 25),
            (90, 51),
            (106, 51),
            (106, 59),
            (90, 59),
            (65, 85),
            (55, 77),
            (45, 85),
            (30, 73),
        ]
    )
    mask = np.zeros((120, 115), bool)
    mask[polygon(*vertices.T)] = True
    return mask, vertices[[0, 6, 9]], vertices[[1, 3, 5, 10, 12]]
