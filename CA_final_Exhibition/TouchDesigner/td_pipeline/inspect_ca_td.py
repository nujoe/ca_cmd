"""Read active CA wiring and parameters without changing the generator."""
import json


def onFrameStart(frame):
    me.par.active = False
    root = op('/project1/glyph_grid_system')
    names = ['glyph_seed_36', 'glyph_ca_pass_01', 'glyph_ca_pass_05',
             'glyph_ca_out_36', 'glyph_generation_display', 'glyph_generation_out',
             'glyph_birth_rule_36', 'glyph_survival_rule_36',
             'glyph_cycle_select_36', 'glyph_sequence_timer_36',
             'glyph_grid_out','glyph_system_out','glyph_system_display',
             'glyph_archive_grid_display','glyph_archive_state']
    result = {'project': project.name, 'nodes': {}, 'allowCooking':root.allowCooking,
              'children':[n.name for n in root.children]}
    for name in names:
        node = root.op(name)
        if node is None:
            result['nodes'][name] = None
            continue
        item = {'inputs': [n.path for n in node.inputs], 'parameters': {}}
        for par in node.pars():
            if node.family == 'CHOP' or par.name in ('pixeldat', 'computedat', 'chop', 'channames', 'length', 'play'):
                item['parameters'][par.name] = {
                    'value': str(par.eval()), 'expression': par.expr, 'mode': str(par.mode)}
        if node.family == 'CHOP':
            item['channels'] = {c.name: float(c[0]) for c in node.chans()}
        result['nodes'][name] = item
    result['display_shader'] = root.op('glyph_system_display').par.pixeldat.eval().text if root.op('glyph_system_display') else None
    op('/project1/segmentation/rgb_inspection').text = json.dumps(result, indent=2)
