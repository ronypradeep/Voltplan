from decision import decide
import math
from collections import Counter

import cv2 as cv
import numpy as np
from skimage.morphology import skeletonize

modes = ("Off","Blue")
directions = [(i, j) for i in (-1, 0, 1) for j in (-1, 0, 1) if i or j]


def blue_ink(img):
    h,s,v=cv.split(cv.cvtColor(img,cv.COLOR_BGR2HSV))
    return ((h>=96)&(h<=129)&(s>=105)&(v>=112)).astype(np.uint8)

def adjacency(points):
    graph = {}
    for x, y in points:
        near = []
        for dx, dy in directions:
            p = x + dx, y + dy
            if p not in points:
                continue
            # Skip diagonal shortcuts around a right-angle corner.
            if dx and dy and ((x + dx, y) in points or (x, y + dy) in points):
                continue
            near.append(p)
        graph[x, y] = near
    return graph


def snap(p, devices):
    options = [
        (math.dist(p, (x, y)), (x, y))
        for x, y, size in devices
        if math.dist(p, (x, y)) <= size * 0.79 + 5
    ]
    return min(options)[1] if options else p


def paths(graph, devices):
    nodes = {p for p, near in graph.items() if len(near) != 2}
    ends = {p: snap(p, devices) for p in nodes if len(graph[p]) == 1}
    if len({q for p, q in ends.items() if p != q}) < 2:
        return
    used = set()
    for node in sorted(nodes):
        for nxt in graph[node]:
            if (node, nxt) in used:
                continue
            chain = [node, nxt]
            while chain[-1] not in nodes:
                a, b = graph[chain[-1]]
                chain.append(a if b == chain[-2] else b)
            used.add((chain[-1], chain[-2]))
            chain[0] = ends.get(node, node)
            chain[-1] = ends.get(chain[-1], chain[-1])
            vertices = (
                cv.approxPolyDP(np.array(chain, np.int32), 3.0, False)
                .reshape(-1, 2)
                .tolist()
            )
            for a, b in zip(vertices, vertices[1:]):
                if math.dist(a, b) >= 2:
                    yield tuple(a), tuple(b)


def trace(img,devices,mode="Blue"):
    if mode not in modes: raise ValueError("Choose Blue or Off")
    if mode=="Off":return []
    positions=[(a["x"],a["y"],a["size"]) for a in devices]
    output=[]
    layer="Blue"
    mask=blue_ink(img)
    if mask.any():
        for x, y, size in positions:
            cv.circle(mask, (x, y), round(size * 0.56), 0, -1)
        n, labels, stats, _ = cv.connectedComponentsWithStats(mask)
        for i in range(1, n):
            x, y, w, h, area = map(int, stats[i])
            if max(w, h) < 9 or area > 500000:
                continue
            local = [
                p
                for p in positions
                if x - p[2] - 6 <= p[0] <= x + w + p[2] + 6
                and y - p[2] - 6 <= p[1] <= y + h + p[2] + 6
            ]
            if len(local)<2:
                # A standalone straight run can also be drawn without devices.
                if min(w,h)<=max(10,max(w,h)*.055) and max(w,h)>=65 and area>=.92*w*h:
                    p=(x,y+h//2) if w>=h else (x+w//2,y)
                    q=[x+w-1,p[1]] if w>=h else [p[0],y+h-1]
                    output.append(dict(kind="Wire",x=p[0],y=p[1],end=q,name="Blue",size=0,score=None,reason="Verify open wire",confirmed=False))
                continue
            skeleton = skeletonize(labels[y : y + h, x : x + w] == i)
            rows, cols = np.nonzero(skeleton)
            if len(rows) > 50000:
                continue
            graph = adjacency(set(zip((cols + x).tolist(), (rows + y).tolist())))
            links = list(paths(graph, local))
            if not links or len(links) > 300:
                continue
            degrees = Counter(p for link in links for p in link)
            if links:
                terminals = {(a, b) for a, b, _ in local}
                branches = sum(d >= 3 for d in degrees.values())
                if branches > len(local) + 2 or len(links) > max(40, 12 * len(local)):
                    continue
                # Prune spurs ending at neither a device nor a junction.
                while links:
                    keep = [
                        (a, b)
                        for a, b in links
                        if (a in terminals or degrees[a] > 1)
                        and (b in terminals or degrees[b] > 1)
                    ]
                    if len(keep) == len(links):
                        break
                    links = keep
                    degrees = Counter(p for link in links for p in link)
            links=list(dict.fromkeys(tuple(sorted(pair)) for pair in links))
            terminals={(a,b) for a,b,_ in local}
            # Merge straight fragments after duplicate skeleton edges are removed.
            while True:
                neighbors={}
                for a,b in links:
                    neighbors.setdefault(a,[]).append(b)
                    neighbors.setdefault(b,[]).append(a)
                for p,near in neighbors.items():
                    if p in terminals or len(near)!=2:
                        continue
                    a,b=near
                    length=math.dist(a,b)
                    cross=abs((b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0]))
                    if cross<=2*length and max(math.dist(a,p),math.dist(b,p))<length:
                        links=[pair for pair in links if p not in pair]
                        if tuple(sorted((a,b))) not in links:
                            links.append(tuple(sorted((a,b))))
                        break
                else:
                    break
            degrees=Counter(p for pair in links for p in pair)
            for a, b in links:
                degree = max(degrees[a], degrees[b])
                reason = (
                    "Check crossing or junction"
                    if degree >= 4
                    else "Verify branch"
                    if degree == 3
                    else "Verify route"
                )
                # Sample the visible span, excluding the device interiors.
                score = None
                if degree < 3:
                    length = math.dist(a,b)
                    trim = { (x,y): size*.55 for x,y,size in positions }
                    start, stop = trim.get(a,0)+1, length-trim.get(b,0)-1
                    if stop-start >= 6:
                        t = np.linspace(start,stop,64)/length
                        xx = np.rint(a[0]+t*(b[0]-a[0])).astype(int)
                        yy = np.rint(a[1]+t*(b[1]-a[1])).astype(int)
                        score = round(100 * float(mask[yy,xx].mean()))
                output.append(
                    dict(
                        kind="Wire",
                        x=a[0],
                        y=a[1],
                        size=0,
                        score=score,
                        reason=reason,
                        name=layer,
                        end=list(b),
                        confirmed=False,
                    )
                )
                if len(output) >= 750:
                    return [decide(a) for a in output]
    return [decide(a) for a in output]
