"""Process-wide admission gate; late frames cannot revive a stopped monitor."""
enabled = True
generation = 0
collectors = []


def stop():
    global enabled, generation
    enabled = False
    generation += 1


def resume():
    global enabled
    enabled = True


def accepts(frame_generation):
    return enabled and frame_generation == generation
