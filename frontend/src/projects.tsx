import { useState, type FormEvent } from 'react'
import { api, organizationPath, type Organization, type Page, type Project, type Task, type TaskStatus } from './api'
import { useMutation, useQuery } from './hooks'
import { Empty, Icon, Loading, Modal, Notice, Pager, QueryError, formatDate } from './ui'

const pageSize = 12
const taskStatuses: Record<TaskStatus, string> = { todo: 'To do', in_progress: 'In progress', done: 'Done' }

type ProjectsProps = { organization: Organization; csrf: string }

export function Projects({ organization, csrf }: ProjectsProps) {
  const [activeProject, setActiveProject] = useState<string>()
  return activeProject
    ? <ProjectDetail key={activeProject} organization={organization} csrf={csrf} id={activeProject} onBack={() => setActiveProject(undefined)} />
    : <ProjectList organization={organization} csrf={csrf} onOpen={setActiveProject} />
}

function ProjectList({ organization, csrf, onOpen }: ProjectsProps & { onOpen: (id: string) => void }) {
  const [offset, setOffset] = useState(0)
  const [creating, setCreating] = useState(false)
  const path = `${organizationPath(organization.id)}/projects`
  const query = useQuery<Page<Project>>(`${path}?limit=${pageSize}&offset=${offset}`)
  return <>
    <header className="project-hero">
      <div><div className="hero-marker"><Icon name="projects" />{organization.name}</div><h1>Projects</h1><p>Organize your team’s work and track tasks by project.</p></div>
      <button className="button primary" onClick={() => setCreating(true)}><Icon name="plus" />New project</button>
    </header>
    {query.loading && <Loading>Loading projects…</Loading>}
    {query.error && <QueryError error={query.error} retry={query.reload} />}
    {query.data && <section aria-label="Project list">
      <div className="section-heading"><h2>All projects</h2><span className="count">{query.data.total}</span></div>
      {query.data.items.length ? <div className="project-grid">{query.data.items.map((project, index) => (
        <button className="project-card" key={project.id} onClick={() => onOpen(project.id)}>
          <span className={`project-icon accent-${index % 3}`}><Icon name="projects" /></span>
          <strong>{project.name}</strong>
          {project.description && <span className="project-description">{project.description}</span>}
          <span className="project-updated">Updated {formatDate(project.updated_at)}</span>
        </button>
      ))}</div> : <Empty icon="projects" title={offset ? 'No projects on this page' : 'No projects yet'}>
        {!offset && <p>Create a project to start adding tasks.</p>}
      </Empty>}
      <Pager offset={offset} total={query.data.total} limit={pageSize} setOffset={setOffset} />
    </section>}
    {creating && <ProjectForm csrf={csrf} path={path} onClose={() => setCreating(false)} onSaved={(project) => onOpen(project.id)} />}
  </>
}

function ProjectDetail({ id, organization, csrf, onBack }: ProjectsProps & { id: string; onBack: () => void }) {
  const path = `${organizationPath(organization.id)}/projects/${encodeURIComponent(id)}`
  const projectQuery = useQuery<Project>(path)
  const [offset, setOffset] = useState(0)
  const [editor, setEditor] = useState<'project' | 'task' | Task>()
  const [deleting, setDeleting] = useState<'project' | Task>()
  const taskQuery = useQuery<Page<Task>>(`${path}/tasks?limit=${pageSize}&offset=${offset}`)
  const project = projectQuery.data

  function tasksChanged() {
    setEditor(undefined)
    setDeleting(undefined)
    if (offset) setOffset(0)
    else taskQuery.reload()
  }

  return <>
    <button className="text-button back-link" onClick={onBack}>All projects</button>
    {projectQuery.loading && <Loading>Loading project…</Loading>}
    {projectQuery.error && <QueryError error={projectQuery.error} retry={projectQuery.reload} />}
    {project && <>
      <header className="page-heading">
        <div><h1>{project.name}</h1>{project.description && <p>{project.description}</p>}</div>
        <div className="actions"><button className="button secondary" onClick={() => setEditor('project')}>Edit project</button><button className="button danger-outline" onClick={() => setDeleting('project')}>Delete project</button></div>
      </header>
      <section aria-label="Tasks">
        <div className="section-heading"><h2>Tasks</h2>{taskQuery.data && <span className="count">{taskQuery.data.total}</span>}<button className="button primary push" onClick={() => setEditor('task')}><Icon name="plus" />New task</button></div>
        {taskQuery.loading && <Loading>Loading tasks…</Loading>}
        {taskQuery.error && <QueryError error={taskQuery.error} retry={taskQuery.reload} />}
        {taskQuery.data && <>
          {taskQuery.data.items.length ? <div className="panel table-wrap"><table>
            <thead><tr><th scope="col">Task</th><th scope="col">Status</th><th scope="col">Actions</th></tr></thead>
            <tbody>{taskQuery.data.items.map((task) => <tr key={task.id}>
              <th scope="row">{task.title}</th><td><span className={`badge task-${task.status}`}>{taskStatuses[task.status]}</span></td>
              <td><div className="actions"><button className="text-button" aria-label={`Edit ${task.title}`} onClick={() => setEditor(task)}>Edit</button><button className="text-button danger-text" aria-label={`Delete ${task.title}`} onClick={() => setDeleting(task)}>Delete</button></div></td>
            </tr>)}</tbody>
          </table></div> : <Empty icon="check" title={offset ? 'No tasks on this page' : 'No tasks yet'}>{!offset && <p>Add a task to track work in this project.</p>}</Empty>}
          <Pager offset={offset} total={taskQuery.data.total} limit={pageSize} setOffset={setOffset} />
        </>}
      </section>
      {editor === 'project' && <ProjectForm csrf={csrf} path={path} project={project} onClose={() => setEditor(undefined)} onSaved={() => {
        setEditor(undefined)
        projectQuery.reload()
      }} />}
      {editor && editor !== 'project' && <TaskForm csrf={csrf} path={`${path}/tasks`} task={editor === 'task' ? undefined : editor} onClose={() => setEditor(undefined)} onSaved={tasksChanged} />}
      {deleting && <DeleteResource csrf={csrf} path={deleting === 'project' ? path : `${path}/tasks/${encodeURIComponent(deleting.id)}`}
        title={deleting === 'project' ? project.name : deleting.title} kind={deleting === 'project' ? 'project' : 'task'}
        onClose={() => setDeleting(undefined)} onDeleted={deleting === 'project' ? onBack : tasksChanged} />}
    </>}
  </>
}

function ProjectForm({ csrf, path, project, onClose, onSaved }: {
  csrf: string; path: string; project?: Project; onClose: () => void; onSaved: (project: Project) => void;
}) {
  const action = useMutation()
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    void action.run((signal) => api<Project>(path, { method: project ? 'PATCH' : 'POST', csrf, signal,
      body: { name: form.get('name'), description: form.get('description') },
    }), onSaved)
  }
  return <Modal title={project ? 'Edit project' : 'New project'} busy={action.busy} onClose={onClose}>
    <Notice>{action.error}</Notice>
    <form className="form" onSubmit={submit}>
      <label>Project name<input name="name" required maxLength={120} defaultValue={project?.name} /></label>
      <label>Description <span className="muted">(optional)</span><textarea name="description" rows={4} maxLength={4000} defaultValue={project?.description} /></label>
      <div className="actions modal-actions"><button type="button" className="button secondary" disabled={action.busy} onClick={onClose}>Cancel</button><button className="button primary" disabled={action.busy}>{action.busy ? 'Saving…' : project ? 'Save changes' : 'Create project'}</button></div>
    </form>
  </Modal>
}

function TaskForm({ csrf, path, task, onClose, onSaved }: {
  csrf: string; path: string; task?: Task; onClose: () => void; onSaved: () => void;
}) {
  const action = useMutation()
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const url = task ? `${path}/${encodeURIComponent(task.id)}` : path
    void action.run((signal) => api<Task>(url, { method: task ? 'PATCH' : 'POST', csrf, signal,
      body: { title: form.get('title'), status: form.get('status') },
    }), onSaved)
  }
  return <Modal title={task ? 'Edit task' : 'New task'} busy={action.busy} onClose={onClose}>
    <Notice>{action.error}</Notice>
    <form className="form" onSubmit={submit}>
      <label>Task title<input name="title" required maxLength={120} defaultValue={task?.title} /></label>
      <label>Status<select name="status" defaultValue={task?.status || 'todo'}>{Object.entries(taskStatuses).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      <div className="actions modal-actions"><button type="button" className="button secondary" disabled={action.busy} onClick={onClose}>Cancel</button><button className="button primary" disabled={action.busy}>{action.busy ? 'Saving…' : task ? 'Save changes' : 'Create task'}</button></div>
    </form>
  </Modal>
}

function DeleteResource({ csrf, path, title, kind, onClose, onDeleted }: {
  csrf: string; path: string; title: string; kind: 'project' | 'task'; onClose: () => void; onDeleted: () => void;
}) {
  const action = useMutation()
  return <Modal title={`Delete ${kind}`} busy={action.busy} onClose={onClose}>
    <p>Delete <strong>{title}</strong>? {kind === 'project' && 'Its tasks will also be deleted.'}</p>
    <Notice>{action.error}</Notice>
    <div className="actions modal-actions"><button className="button secondary" disabled={action.busy} onClick={onClose}>Cancel</button><button className="button danger" disabled={action.busy} onClick={() => void action.run((signal) => api(path, { method: 'DELETE', csrf, signal }), onDeleted)}>{action.busy ? 'Deleting…' : `Delete ${kind}`}</button></div>
  </Modal>
}
