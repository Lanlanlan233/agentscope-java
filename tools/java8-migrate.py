import os
import re
import shutil
import glob

BASE_DIR = r'D:\开发项目\agentscope-java\agentscope-core\src\main\java'
BACKUP_SUFFIX = '.bak'

stats = {'records': 0, 'sealed': 0, 'switch_expr': 0, 'text_blocks': 0, 'files_changed': 0}

def backup(filepath):
    bak = filepath + BACKUP_SUFFIX
    if not os.path.exists(bak):
        shutil.copy2(filepath, bak)

def convert_record(match):
    stats['records'] += 1
    indent = match.group(1) or ''
    modifiers = match.group(2) or ''
    name = match.group(3)
    params_str = match.group(4).strip()
    
    # Parse parameters
    if not params_str:
        params = []
    else:
        params = []
        depth = 0
        current = ''
        for ch in params_str:
            if ch in '({[':
                depth += 1
                current += ch
            elif ch in ')}]':
                depth -= 1
                current += ch
            elif ch == ',' and depth == 0:
                params.append(current.strip())
                current = ''
            else:
                current += ch
        if current.strip():
            params.append(current.strip())
    
    # Generate class
    fields = []
    constructor_params = []
    constructor_body = []
    for p in params:
        p = p.strip()
        parts = p.rsplit(' ', 1)
        if len(parts) == 2:
            ptype, pname = parts
        else:
            ptype = 'String'
            pname = parts[0]
        fields.append(f'    private final {ptype} {pname};')
        constructor_params.append(f'{ptype} {pname}')
        constructor_body.append(f'        this.{pname} = {pname};')
    
    all_fields = '\n'.join(fields)
    all_params = ', '.join(constructor_params)
    all_body = '\n'.join(constructor_body)
    
    # Build getters
    getters = []
    for p in params:
        p = p.strip()
        parts = p.rsplit(' ', 1)
        if len(parts) == 2:
            ptype, pname = parts
        else:
            ptype = 'String'
            pname = parts[0]
        getter_name = pname[0].upper() + pname[1:]
        getters.append(f'\n    public {ptype} {pname}() {{\n        return {pname};\n    }}')
    
    all_getters = ''.join(getters)
    
    class_def = f'{indent}{modifiers}class {name} {{\n'
    if all_fields:
        class_def += f'{all_fields}\n\n'
    class_def += f'    public {name}({all_params}) {{\n{all_body}\n    }}'
    class_def += all_getters
    class_def += '\n'
    
    # Add equals, hashCode, toString
    if params:
        eq_fields = ', '.join(p.split()[-1] for p in params if p.strip())
        class_def += f'''
    @Override
    public boolean equals(Object o) {{
        if (this == o) return true;
        if (o == null || getClass() != o.getClass()) return false;
        {name} that = ({name}) o;
        return java.util.Objects.equals({eq_fields.split(', ')[0] if ',' not in eq_fields else eq_fields.replace(', ', ', that.')}, that.{eq_fields.split(', ')[0] if ',' not in eq_fields else eq_fields.split(', ')[-1]});
    }}

    @Override
    public int hashCode() {{
        return java.util.Objects.hash({eq_fields});
    }}

    @Override
    public String toString() {{
        return "{name}[" + {', '.join(f'{p.split()[-1]}=" + {p.split()[-1]} + "'" for p in params)} + "]";
    }}
'''
    
    class_def += f'{indent}}}'
    return class_def

def convert_switch_expr(content):
    """Convert Java 14+ switch expressions to traditional switch statements."""
    # This is complex. For now, handle the simple arrow cases.
    # This won't handle all cases perfectly.
    lines = content.split('\n')
    result = []
    i = 0
    while i < len(lines):
        line = lines[i]
        # Check for switch that uses -> syntax
        if re.search(r'\bswitch\s*\(', line) and not line.strip().startswith('//'):
            # Look for arrow cases
            has_arrow = False
            j = i
            brace_depth = 0
            # Scan until end of switch block
            while j < len(lines):
                stripped = lines[j].strip()
                if '{' in stripped:
                    brace_depth += stripped.count('{') - stripped.count('}')
                if '->' in stripped and brace_depth > 0:
                    has_arrow = True
                    break
                if brace_depth <= 0 and j > i:
                    break
                j += 1
            
            if has_arrow:
                # Try to convert this switch
                new_lines = []
                j = i
                in_switch = False
                switch_depth = 0
                while j < len(lines):
                    line_j = lines[j]
                    if 'switch' in line_j and '(' in line_j and not in_switch:
                        in_switch = True
                        new_lines.append(line_j)
                        # Find opening brace
                        if '{' in line_j:
                            switch_depth += line_j.count('{') - line_j.count('}')
                        j += 1
                        continue
                    
                    if in_switch:
                        # Update depth
                        switch_depth += line_j.count('{') - line_j.count('}')
                        
                        stripped = line_j.strip()
                        indent = line_j[:len(line_j) - len(line_j.lstrip())]
                        
                        # Handle arrow cases
                        if '->' in stripped and not stripped.startswith('//') and not stripped.startswith('*'):
                            # Try to convert
                            parts = stripped.split('->', 1)
                            case_part = parts[0].strip()
                            body_part = parts[1].strip()
                            
                            # Handle 'case X, Y' -> multiple case labels
                            case_labels = case_part.split(',')
                            for cl in case_labels:
                                cl = cl.strip()
                                if cl.startswith('case '):
                                    new_lines.append(f'{indent}{cl}:')
                                elif cl.startswith('default'):
                                    new_lines.append(f'{indent}default:')
                            
                            # Handle body
                            if body_part.startswith('{'):
                                new_lines.append(f'{indent}{body_part}')
                            elif body_part.endswith(';'):
                                new_lines.append(f'{indent}    {body_part}')
                            elif body_part.startswith('yield '):
                                new_lines.append(f'{indent}    {body_part[6:]};')
                            else:
                                # expression body
                                new_lines.append(f'{indent}    {body_part};')
                                new_lines.append(f'{indent}    break;')
                            
                            stats['switch_expr'] += 1
                            j += 1
                            continue
                        
                        new_lines.append(line_j)
                        
                        # End of switch
                        if switch_depth <= 0:
                            in_switch = False
                            result.extend(new_lines)
                            j += 1
                            break
                    else:
                        new_lines.append(line_j)
                    
                    j += 1
                i = j
                continue
        result.append(line)
        i += 1
    return '\n'.join(result)

def convert_text_blocks(content):
    """Convert Java text blocks to string concatenation."""
    pattern = r'"""\s*\n(.*?)"""'
    
    def replace_text_block(match):
        stats['text_blocks'] += 1
        text = match.group(1)
        # Process the text block content
        lines = text.split('\n')
        result_parts = []
        for line in lines:
            # Strip leading whitespace common to all lines
            stripped = line.strip()
            if stripped:
                # Escape special characters
                escaped = stripped.replace('\\', '\\\\').replace('"', '\\"')
                result_parts.append(escaped)
        
        if len(result_parts) == 0:
            return '""'
        elif len(result_parts) == 1:
            return f'"{result_parts[0]}"'
        else:
            joined = ' + \n                    '.join(f'"{p}"' for p in result_parts)
            return joined
    
    return re.sub(pattern, replace_text_block, content, flags=re.DOTALL)

def fix_file(filepath):
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()
    
    original = content
    
    # 1. Convert text blocks first
    content = convert_text_blocks(content)
    
    # 2. Remove sealed
    content = re.sub(r'\bsealed\s+(class|interface)\b', r'\1', content)
    content = re.sub(r'\bnon-sealed\s+', '', content)
    content = re.sub(r'\s+permits\s+[\w.,\s]+(?=\{)', '', content)
    
    # 3. Remove 'permits' clauses (might appear on same line as class declaration)
    content = re.sub(r'permits\s+[\w.,\s]+\{', '{', content)
    
    if 'sealed' in original and 'sealed' not in content:
        stats['sealed'] += 1
    
    # 4. Convert records to classes
    # Match: modifiers? record Name(params) { ... }
    record_pattern = r'(\s*)((?:public\s+|private\s+|protected\s+|static\s+|final\s+)*)(record\s+)(\w+)\s*(\([^)]*\))\s*(?:\{([^}]*)\})?'
    
    def record_replacer(m):
        stats['records'] += 1
        indent = m.group(1) or ''
        modifiers = m.group(2) or ''
        name = m.group(4)
        params_str = m.group(5)
        
        # Parse params
        inner = params_str.strip('()').strip()
        if not inner:
            params = []
        else:
            params = [p.strip() for p in inner.split(',')]
        
        fields = []
        getters = []
        for p in params:
            if not p:
                continue
            parts = p.rsplit(' ', 1)
            if len(parts) == 2:
                ptype, pname = parts
            else:
                ptype = 'String'
                pname = parts[0]
            fields.append(f'{indent}    private final {ptype} {pname};')
            getter_name = pname[0].upper() + pname[1:]
            getters.append(f'{indent}    public {ptype} {pname}() {{ return {pname}; }}')
        
        body = ''
        if m.group(6):
            body = m.group(6)
        
        result = f'{indent}{modifiers}class {name} {{\n'
        if fields:
            result += '\n'.join(fields) + '\n\n'
        # Constructor
        ctor_params = ', '.join(params)
        result += f'{indent}    public {name}({ctor_params}) {{\n'
        for p in params:
            if not p:
                continue
            pname = p.rsplit(' ', 1)[-1]
            result += f'{indent}        this.{pname} = {pname};\n'
        result += f'{indent}    }}\n\n'
        # Getters
        if getters:
            result += '\n'.join(getters) + '\n'
        # Body
        if body.strip():
            result += '\n' + body.strip('\n')
        result += f'\n{indent}}}'
        return result
    
    content = re.sub(record_pattern, record_replacer, content)
    
    # 5. Handle body-only records (records without explicit body {})
    # Already covered above
    
    if content != original:
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(content)
        stats['files_changed'] += 1
        return True
    return False

def main():
    # First pass: text blocks, sealed, records
    for root, dirs, files in os.walk(BASE_DIR):
        for f in files:
            if f.endswith('.java'):
                filepath = os.path.join(root, f)
                backup(filepath)
                if fix_file(filepath):
                    print(f'  [MODIFIED] {os.path.relpath(filepath, BASE_DIR)}')
    
    # Second pass: switch expressions (needs to run after structural changes)
    print('\n--- Switch expression conversion pass ---')
    for root, dirs, files in os.walk(BASE_DIR):
        for f in files:
            if f.endswith('.java') and not f.endswith('.bak'):
                filepath = os.path.join(root, f)
                with open(filepath, 'r', encoding='utf-8') as fh:
                    content = fh.read()
                if '->' in content:
                    new_content = convert_switch_expr(content)
                    if new_content != content:
                        with open(filepath, 'w', encoding='utf-8') as fh:
                            fh.write(new_content)
                        stats['files_changed'] += 1
                        print(f'  [MODIFIED] {os.path.relpath(filepath, BASE_DIR)}')
    
    print(f'\n=== Summary ===')
    print(f'Files changed: {stats["files_changed"]}')
    print(f'Records converted: {stats["records"]}')
    print(f'Sealed classes fixed: {stats["sealed"]}')
    print(f'Switch expressions converted: {stats["switch_expr"]}')
    print(f'Text blocks converted: {stats["text_blocks"]}')

if __name__ == '__main__':
    main()
